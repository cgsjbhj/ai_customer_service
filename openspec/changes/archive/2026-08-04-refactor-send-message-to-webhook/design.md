## Context

当前 `POST /conversations/messages/send` 通过 JWT (`get_current_user`) 认证，消费端 `AgentTaskConsumer` 通过 `callback_url` 简单 HTTP POST 回调外部系统。有机云作为企微机器人平台，有自己的认证体系（accessKey/accessSecret 换取 token）和消息发送 API，需要适配器模式封装。

### 现有架构约束
- 客户端的 WS 会话超时 `IDLE_TIMEOUT = 90s`（`chat_ws.py:44`）
- 消息发布走 protobuf 序列化 → Redis Stream（`task_stream`）
- 消费者通过 `call_agent()` 调用 LangGraph，回写 PG `Conversation.messages_json`
- FileRecord 去重/登记已有成熟模式（`chat_image_service.register_file_record`）
- WecomExternalUser 表按 name 可匹配企微用户身份

## Goals / Non-Goals

**Goals:**
- `send_message` 端点同时支持 JWT 模式和 webhook 匿名模式，通过 `robotKey` 字段自动区分
- 有机云适配器封装 login 鉴权、token 缓存、消息发送和 401 重试逻辑
- 图片消息两段合并（chat.message + message.image），消费者上传 COS 并登记
- Webhook 消费者：Agent 回复后通过适配器回发消息到有机云
- 消息按 senderName 匹配 WecomExternalUser 后写入 PG Conversation

**Non-Goals:**
- 不支持除有机云外的其他外部系统（适配器接口预留扩展但不实现飞书/钉钉等）
- 不修改现有 JWT 模式的业务流程和 protobuf 序列化
- 不处理消息撤回/编辑等高级企微功能
- 不回写 protobuf 任务到 task_stream（webhook 任务走独立 JSON stream）

## Decisions

### Decision 1: 双模式通过 robotKey 字段区分

**选择**: 在 `SendMessageRequest` 中新增 `robotKey` 可选字段。请求体含 `robotKey` 时走 webhook 模式（IP 白名单校验 + 匿名），不含时走现有 JWT 模式。

**理由**: 同一端点避免路由碎片化；字段存在性判断比 header/query 参数更可靠；前端调用不受影响（不传 robotKey）。

**替代方案**: 新建独立 `/webhook/message` 端点 → 拒绝，用户明确要求改造现有端点。

### Decision 2: Webhook 任务走独立 JSON Stream

**选择**: 新建 `webhook_task_stream`，webhook 任务以 JSON 发布（不经过 protobuf）。

**理由**: protobuf `TaskMessage` 八字段契约不适合 webhook 场景（需要 robotKey、send_source、conversationId、pic 等额外字段）。独立 stream 避免污染现有 protobuf 消费者。JSON 便于调试和扩展。

### Decision 3: robotKey 映射配置存储

**选择**: 使用 Python 配置字典（通过 pydantic-settings 加载环境变量 JSON），启动时解析为映射表。

**格式**: `WEBHOOK_ROBOT_CONFIG={"104fd...320":{"agent_id":"customer_service","send_source":1,"access_key":"...","access_secret":"...","api_base_url":"https://..."}}`

**理由**: 当前仅一个 robotKey 对应一个 agent，不需要数据库级别配置。后续多租户场景可迁移到 DB 或 Redis Hash。

### Decision 4: 适配器 token 缓存

**选择**: Redis key `adapter:token:{robot_key}` → `{"accessToken":"...","expireAt":<timestamp>}`。每次 send_message 前检查 expireAt，过期则重新 login。401 响应时强制重登 + 重试（最多 3 次）。

**理由**: 多 worker 共享 token 避免重复登录；Redis TTL 与有机云 expireMinutes 对齐；401 重试覆盖 token 被撤销的边缘情况。

### Decision 5: 图片两段合并

**选择**: Redis key `webhook:image:{messageId}` 缓存第一阶段 `chat.message`（TTL 10min）。第二阶段 `message.image` 到达时读取缓存、合并字段、删除缓存 key、发布任务。若第二阶段未在 10min 内到达，缓存过期自动丢弃。

**理由**: 有机云图片消息分两条通知但 msgSvrID 相同；10min 足够覆盖网络延迟；过期自动丢弃防止 Redis 内存泄漏。

### Decision 6: IP 白名单校验

**选择**: 配置 `WEBHOOK_IP_WHITELIST: List[str]`，webhook 模式下通过 `request.client.host` 校验。白名单为空时（开发环境）跳过校验。

**理由**: 最小安全边界，防 robotKey 泄露后被任意 IP 调用。不校验 JWT 模式（JWT 自身提供足够安全）。

### Decision 7: 图片先 MD5 去重再决定上传

**选择**: 消费者下载图片字节后，先计算 MD5，查 `file_records` 表是否已有同 MD5 记录。命中则跳过 COS 上传直接复用（ref_count+1），未命中才上传 COS 并新建 file_record。

**理由**: 同一图片可能被多次发送（群聊转发等），先 MD5 预检可避免重复上传浪费带宽和 COS 存储。与 `chat_image_service.register_file_record` 的去重模式一致，复用现有 `FileRecordRepository.find_by_md5()` + `increment_ref()` 能力。

## Risks / Trade-offs

- **[robotKey 泄露风险]**：仅靠 robotKey 校验，无 HMAC 签名。→ 缓解：IP 白名单限制来源；后续可升级 HMAC。
- **[图片缓存并发]**：同一 conversationId 下多次图片消息的 messageId 理论上不冲突。→ 若冲突（极小概率），后到达的消息覆盖前者。
- **[适配器重登录并发]**：多个 worker 同时发现 token 过期可能并发 login。→ 缓解：登录接口幂等（有机云文档说明延长 token 有效期）；可用分布式锁进一步保护。
- **[session 映射 TTL 与 WS 不同步]**：Redis 映射 key TTL=90s 与 WS IDLE_TIMEOUT 一致，但 WS 断开不会主动清映射。→ 影响小：映射 key 到期自动清除，新消息重新创建。
