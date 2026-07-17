## Context

现有对话消息流是高度解耦的异步管道：前端 `POST /conversations/messages/send` 写占位消息对 → 发布 protobuf 任务到 Redis Stream `task_stream` → 独立消费者进程 `call_agent`（`graph.ainvoke`，**同步整段、非流式**）→ 回写 PG → 写未读缓存 `answer:unread:{session_id}` → 前端每 5 秒 `POST /conversations/messages/poll` 拉取。

约束与现状：
- `call_agent`（`app/agents/runner.py`）同步返回完整字符串，非流式
- `session_id` 当前由前端 `crypto.randomUUID()` 生成
- 全局认证 `Depends(get_current_user)` 仅作用于 HTTP（解析 `Authorization` header），不作用于 WebSocket
- 消费者进程同时服务知识库导入（`knowledge_import_stream`），废弃对话 Stream 不影响知识库
- 统一响应契约 `ApiResponse{code, msg, data}`，`code=0` 成功

## Goals / Non-Goals

**Goals:**
- 前端对话低延迟实时推送（WebSocket 替代 5 秒轮询）
- 二进制高效帧序列化（msgpack）
- WS 鉴权模型适配（消息体携带 token）
- 消息可靠持久化（进程崩溃不丢）
- 会话列表读己写一致
- 保留外部系统的异步对话通道（send_message + webhook）

**Non-Goals:**
- Agent 流式输出（打字机逐 token）—— 本次保持 `ainvoke` 同步整段回复
- 多端会话同步（同一用户多设备实时同步）
- 会话运行时切换——一个连接一个会话，切换需重连
- 重构现有 `call_agent` 内部实现（仅复用）

## Decisions

### Decision 1: 双管道架构，共享 call_agent
前端走 WS 内联同步（实时），外部系统走 `send_message` 异步 Stream（解耦），两者仅在 `call_agent` 汇合。
**为什么**：前端追求低延迟（内联最快），外部系统追求解耦与水平扩展（异步管道），共享底层 agent 避免重复实现。
**备选**：① 统一 WS（外部系统也连 WS）—— 违背"两者都保留"诉求；② 统一异步管道 + WS 仅做推送（需连接管理器 + 用户ID→WS映射 + Redis Pub/Sub，复杂度 2-3 倍）。

### Decision 2: msgpack 扁平 map + 字符串 type
每帧为 msgpack 编码的 map，`type` 字段（字符串）区分语义类型。
**为什么**：前端 `decode()` 出来即 JS 对象、后端 `unpackb()` 出来即 dict，DevTools 可读，字段与 HTTP 契约对齐。
**备选**：① 数组信封 `[int码, payload]`——省字节但需查码表、可读性差；② msgpack ext 类型码——需前后端注册 ExtensionCodec，调试困难，过度工程。

### Decision 3: 统一响应信封 {type, code, msg, data, v}，嵌套 data
所有服务端→客户端消息统一该信封；`code=0` 成功，非 0 为 `ErrorCode`；业务字段进 `data`，失败时 `data=null`。
**为什么**：与现有 HTTP `ApiResponse{code,msg,data}` 心智完全镜像，前端一套响应处理逻辑通吃 HTTP 与 WS。
**备选**：① 平铺业务字段到顶层（信封混杂）；② 保留 `auth_ok`/`auth_fail` 区分成败的 type（`code` 与 `type` 语义重复）。

### Decision 4: WS 鉴权状态机（消息体 token，免全局认证）
WS endpoint 不挂全局 `Depends(get_current_user)`（类似 auth.router 单独挂载），连接后 `UNAUTHENTICATED` 状态仅接受 `auth` 帧，解析 token 经 `decode_access_token` 鉴权，通过转 `AUTHENTICATED`，失败回 `auth_fail` 并关闭连接。
**为什么**：WS 无法用 header 依赖注入（浏览器原生 WS 不便加自定义 header），token 在消息体内。
**备选**：① 握手 query param 带 token（URL 暴露 token，日志泄漏风险）；② WS subprotocol 带 token（浏览器兼容性与代理穿透差）。

### Decision 5: 懒持久化 session_id（第 2 条消息时落库，含第 1 条）
第 1 条消息仅在 WS 连接内存处理 + 回复，不落 PG；第 2 条消息时生成 `session_id`（uuid4）并同步建会话壳（`messages_json=[#1, #2]`）；仅发 1 条就断开的对话不进会话列表。
**为什么**：仅发 1 条的试探性对话不应污染会话列表与存储；第 2 条确认是真实会话才持久化。
**备选**：① 第 1 条即落库（违背"第二次才生成"需求）；② 鉴权给临时标记、第 2 条转正式 sid（多余的状态转换复杂度）。

### Decision 6: 会话壳同步建（保证会话列表读己写一致）
第 2 条消息生成 `session_id` 时，WS handler **同步** INSERT Conversation 记录后再 push reply。
**为什么**：`session_id` 已同步生成并随 reply 给前端，前端会立即刷新会话列表；同步建壳保证列表立即可见，避免"拿到 sid 却查不到会话"的竞态。
**备选**：会话壳也走 persist_stream 异步建（前端需重试/延迟刷新列表，体验差）。

### Decision 7: 消息追加走 persist_stream + 持久化消费者
第 3 条及以后的消息，WS handler 发"追加任务"到新 Redis Stream `persist_stream`，独立持久化消费者消费并落库（PEL 重试，进程崩溃不丢）。
**为什么**：客服聊天记录需完整（审计、续聊历史不能缺），Stream + 消费者提供可靠重试，不阻塞 reply 推送。
**备选**：① `asyncio.create_task` 进程内 fire-and-forget（进程崩溃丢最后几条）；② 维持同步落库（占用回复关键路径）。

### Decision 8: 持久化消费者用 PG 行锁（FOR UPDATE）防丢失更新
异步追加的"读 messages_json → append → 写回"经 `SELECT ... FOR UPDATE` 串行化。
**为什么**：多条追加任务可能并发执行，无锁会丢失更新（后写覆盖先写）。
**备选**：① per-session asyncio.Lock（多端登录同一 session 时进程内锁不够）；② JSONB 原子追加操作（SQLAlchemy ORM 不直接支持）。

### Decision 9: persist 任务用 JSON 序列化（非 protobuf）
持久化任务载荷用 JSON 编码发布到 `persist_stream`。
**为什么**：内部任务字段多变，JSON 灵活；与现有知识库导入消费者（`handle_knowledge_import` 的 JSON 风格）一致；对话计算任务 `task_stream` 保持 protobuf。
**备选**：protobuf（需新增/改 `.proto`，对内部持久化任务过度）。

### Decision 10: send_message webhook 回调替代 poll
`send_message` 请求体新增 `callback_url`，消费者补全 answer 后 POST 回调该 URL（携带回答数据）；删除 `/conversations/messages/poll`。
**为什么**：poll 删除后，外部系统经 send_message 发起的异步回答需有获取途径；webhook 是最解耦的方式。
**备选**：① 保留 poll 仅外部系统用（违背"去掉 poll"指令）；② 新增替代查询接口（外部系统仍需轮询）；③ 外部系统也走 WS（违背"两者都保留"）。

### Decision 11: 应用层 ping/pong 心跳（30s 间隔 / 90s 超时）
客户端每 30s 发 `{type:"ping"}`，服务端立即回 `{type:"pong"}`；服务端 90s 未收到任何客户端消息则判定半开连接并主动关闭。
**为什么**：防 Nginx/网关 60-120s 空闲超时掐连；业务可见、可统计、跨实现一致。
**备选**：① 协议层 WS Ping/Pong 控制帧（Starlette 层控制不灵活）；② MVP 不做（空闲连接被掐断的运维隐患）。

### Decision 12: 续聊历史会话——auth 可选带 session_id
`auth` 帧可选携带 `session_id`：不带=新建会话（懒持久化）；带=续聊历史会话（校验归属后绑定该 sid，跳过懒持久化）。
**为什么**：支持历史会话续聊场景，不违背"一个连接一个会话"。
**备选**：历史会话仅只读查看（list_messages）、不支持 WS 续聊（体验受限）。

### Decision 13: 欢迎语用 settings 常量
`settings.WELCOME_MESSAGE`（`.env`）。
**为什么**：最轻量，无需 model/迁移。
**备选**：① DB 配置表（需迁移 + 管理端点）；② Redis 配置（配置散落）。

### Decision 14: 协议版本字段 v
每帧顶层携带 `v: int`（当前 = 1）。
**为什么**：成本仅 1 字节/帧，未来协议升级（如 v2 改字段语义）有逃生通道，服务端按 `v` 分流。

## Risks / Trade-offs

- **[WS 鉴权状态机自实现]** → 严格状态校验（UNAUTH 态拒绝一切非 auth 帧）+ 鉴权失败立即关连接 + 集成测试覆盖
- **[懒持久化第 1 条仅存内存]** → 进程崩溃丢失第 1 条（可接受：仅发 1 条的试探性对话本就不落库）
- **[异步追加并发丢失更新]** → persist 消费者 `FOR UPDATE` 行锁串行化 + 集成测试验证并发
- **[webhook 回调外部系统不可达]** → 消费者层重试 + 失败仅记 log（不阻塞 Stream 消费），避免毒丸消息卡死队列
- **[msgpack 调试不直观]** → 后端日志记录 decode 后的 dict；前端开发期提供 debug 解码辅助
- **[双管道 call_agent 共享]** → 统一封装在 `runner.call_agent`，两条路径调用同一入口，避免逻辑分叉
- **[poll 删除是 BREAKING]** → 保留到前端 WS 切换验证通过后，最后一步删除；提供回滚窗口

## Migration Plan

1. **后端先行**：实现 WS endpoint + persist_stream 消费者 + send_message webhook + msgpack 协议层 + 欢迎语 settings；poll 暂保留
2. **proto 扩展**：`task_message.proto` 增加 `callback_url`，消费者补全后回调
3. **前端切换**：实现 `useChatWs` composable，`ConversationTestView` 改用 WS，移除 `pollMessages` 与轮询定时器
4. **验证**：接口测试（WS 鉴权/消息/懒持久化、webhook）+ E2E（对话全流程）
5. **移除 poll**（最后一步）：确认前端与外部系统无 poll 依赖后删除端点 + schema + `_poll_from_unread`
6. **回滚策略**：poll 保留至步骤 4 验证通过，步骤 5 删除前可随时回滚前端到轮询

## Open Questions

- webhook 回调的重试次数与退避策略细节（实现时定，初版建议 3 次指数退避）
- persist_stream 消费者并发实例数（实现时按负载定，初版单实例足够）
