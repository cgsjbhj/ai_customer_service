## Context

见 proposal.md - Why。既有事实：webhook 消费者顺序为 call_agent → 回发 → 落库；`conversations.user_id` 为 Integer；回声循环由有机云回推机器人自身消息（messageId 带 `gm-` 前缀，单机器人多群部署）驱动，每条回声为新任务（messageId 全局唯一，已由 stream 导出数据证实无重复消费）；全部 stream 发布无 maxlen、消费无删除。

## Goals / Non-Goals

**Goals**
- webhook 会话按外部会话（群）维度归属，字符串 conversation_id 直接落库，int32 溢出问题从根消失。
- 落库失败不再伴随不可撤回的外部推送；失败显式 DROP，webhook 消费者全路径零 RETRY/零 PEL 滞留。
- 回声在入口与消费双侧拒收，断新增 + 清存量。
- Stream 条目有硬上限（50000）且消费完成即删，长期运行内存有界。

**Non-Goals**
- 不做 senderId→user_type 身份映射过滤（属 `webhook-message-filter` change，为根治方案；本 change 的 gm- 前缀判断为止血快速路径，两者互补）。
- 不做 messageId 幂等去重（对链式新消息无效，已被数据证实）。
- 不引入 XAUTOCLAIM 真重投机制（RETRY 语义保持现状，条目保留但不重投）。
- 不做「占位 question → 补全 answer」两段式写入。

## Decisions

### Decision 1: user_id 改 String(64) 并存 conversation_id 完整原值
`Integer` → `String(64)`；webhook 模式存 `task["conversation_id"]` 原值（含 `R:` 前缀），JWT 模式存 `str(users.id)`。
- 理由：会话归属应为外部会话（群）维度而非某条消息的发送者；字符串原值保留前缀、对未来任何外部 ID 格式免疫；溢出问题随类型更换彻底消失。
- 代价（已知晓并接受）：查询/写入侧适配点见 tasks 2.x（含 `chat_ws.py` WebSocket 链路三处，评审 C1 显式任务化）；migration 降级受限（见 Migration Plan）。
- 备选否决：BigInteger+数字提取（丢前缀、非数字需兜底）；映射 `wecom_external_users` 自增 ID（依赖未落地 change）。

### Decision 2: 落库值由消费者决定，payload 契约不变
任务 payload 的 `user_id`（senderId）字段保留原语义供 agent 使用；`_write_conversation` 落库值改由 `task["conversation_id"]` 决定。
- 理由：stream 内积压的旧格式任务（user_id=64 位 senderId）无需清队列即可被新代码安全消费——消费者不信任载荷 user_id 作为落库来源。protobuf `TaskMessage.user_id`(int64) 契约不动，仅查询侧转 str。

### Decision 3: resolve 前置 + 换序 + 全路径 PermanentConsumerError
`process_message` 调整为 robotKey 解析（前置 fail-fast：配置缺失直接 DROP，不烧 LLM，评审 S1）→ call_agent → `_write_conversation` → `send_message`；落库与回发两段的非 CancelledError 异常一律 `PermanentConsumerError`。
- 理由：本架构无重投递（RETRY=滞留 PEL 死信），webhook 场景重试唯一收益是补落库，但推送副作用已发生或永不会再发生；显式 DROP + error 日志可观测、可人工补偿。`send_message` 的 httpx 网络异常当前会抛出→RETRY，一并收敛，使该消费者零 RETRY。resolve 前置的理由：配置缺失是确定性失败，若留在落库之后才暴露，会产生「已落库却被 DROP」的语义矛盾记录并浪费一次 LLM 调用。

### Decision 4: 回声双层拒收，返回 200 不报错
API 入口（`_send_message_webhook`，**函数最前——IP 白名单与请求日志之前**，审查 W1 修订：置于白名单后会在白名单恢复期因来源 IP 解析失败 403 诱发回声重推风暴）与消费者（`process_message` 解包后、call_agent 之前）各加 `messageId.startswith("gm-")` 判断：入口记 warning 后返回 `success(_empty_pair())`；消费者记 warning 后直接 return（正常 ACK）。
- 理由：入口断新增（零下游成本），消费者清存量（stream 内已积压的 gm- 任务不再触发 LLM/推送）；返回非 2xx 会诱发外部平台重推，200 空 pair 是"礼貌拒绝"。
- 边界（已知晓）：gm- 为观测契约（平台回带发送方 messageId），非文档承诺；机器人经其他途径发送的消息不带该前缀，识别不了——由 `webhook-message-filter` 的 senderId 身份过滤根治。

### Decision 5: maxlen=50000 + 消费终态 XDEL
- 发布侧：`RedisStreamProducer.publish/publish_json` 传 `maxlen=50000`（FastStream publish 原生参数，即 `XADD MAXLEN ~ 50000`），四处发布全部生效；实现时若该参数在当前 FastStream 版本不可用，降级为发布后周期 `XTRIM`（实现期验证，不影响契约）。
- 消费侧：`decode_raw_message` 返回 `(body, entry_id)` 元组——**条目 ID 必须取自 `message.raw_message["message_ids"][0]`，不能取 `message.message_id`**（后者是 FastStream 生成的随机 UUID `gen_cor_id()`，非 Redis 条目 ID，审查 C1 实证修正；拿不到时返回空串跳过 XDEL），`handle_message` 在结果为 SUCCESS/DROP 后 `XDEL`，RETRY 保留；XDEL 复用 broker 已建连接（`broker._connection`，FastStream 内即 redis.asyncio 客户端），不新建连接池。
- 已被 trim/XDEL 的条目上执行 XACK 无害（Redis 对不存在 ID 的 ack 不报错），与 ACK 流程无冲突。

## Risks / Trade-offs

- [migration 降级受限] → 一旦写入 `R:...` 行，列无法降回 int。缓解：应用层可独立回滚（新代码写读均 str，旧代码不可混跑）；升级前快照；在发布说明中标注"列变更单向"。
- [gm- 前缀为观测契约] → 平台若改带回带行为则失效。缓解：`webhook-message-filter` 落地 senderId 身份过滤后取代。
- [str 列查询侧漏改导致运行时错误] → 以 grep 清单逐点核对（tasks 2.x，`chat_ws.py` 三处已显式任务化，评审 C1），测试覆盖 JWT 全链路（创建/列表/查询/追加）+ WS 续聊链路（tasks 6.7）。
- [XDEL 与 PEL 死信残留] → RETRY 条目及历史死信不删；上线后重启消费者触发 `_purge_stale_pending` 清理存量 PEL，stream 历史由 maxlen 自然收敛。
- [maxlen 修剪丢失审计历史] → 消息原文已进日志（入口/消费两级），stream 不承担审计职责。

## Migration Plan

1. 执行 Alembic migration：`ALTER TABLE conversations ALTER COLUMN user_id TYPE VARCHAR(64) USING user_id::text`（int→text 全量可转，小表秒级）。
2. 发布新版本（web + consumer 同批，避免新旧代码混写两种类型）。
3. 重启消费者进程：触发 `_purge_stale_pending` 清理存量 PEL 死信。
4. 回滚：应用回退至旧版本前，须确认新版本运行期间未写入 webhook 会话（`user_id LIKE 'R:%'` 为空）；否则列保持 varchar（旧代码不可用 str 列，需热修读侧）。——即列变更事实单向，回滚窗口在首次写入 webhook 会话之前。

## Open Questions

（无）
