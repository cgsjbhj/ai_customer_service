## Why

线上机器人回声事故暴露四个叠加缺陷：其一，`conversations.user_id` 为 `Integer`(int32)，webhook 模式写入的有机云 `senderId` 是 64 位企微用户 ID，asyncpg 抛 `DataError` 导致该用户所有对话永久落库失败；其二，消费者「先推送后落库」的副作用顺序使每次落库失败前消息已不可撤回地发到群里，失败又被归为 RETRY 滞留 PEL 无限堆积；其三，有机云会把机器人自己发出的回复（messageId 带 `gm-` 前缀）原样推回 webhook，入口无过滤导致机器人对自己的回复无限自答（回声循环），单机器人在多个群均暴露此风险；其四，全部 Redis Stream 发布侧无 maxlen、消费侧无删除，stream 条目与 PEL 只增不减，长期运行内存无上界，故障期更会指数爆炸。

## What Changes

- **user_id 改 String 并存外部会话 ID**：`conversations.user_id` 从 `Integer` 改为 `String(64)`；webhook 模式存 `conversation_id` 完整原值（如 `R:10742606173158961`，群会话维度归属，不再存 senderId）；JWT 模式存 `str(users.id)`。同步适配所有写入与查询侧（端点/repository/两消费者）。
- **Stream 生命周期治理（A+B）**：全部发布调用带 `maxlen=50000`（`XADD MAXLEN ~`，爆炸硬上限）；消费完成（SUCCESS/DROP）后 `XDEL` 删除 stream 条目，RETRY 保留。
- **回声拒收**：webhook API 入口对 `messageId` 以 `gm-` 为前缀的请求直接短路返回 200 空 pair；消费者对同前缀积压任务静默丢弃（清存量）。
- **副作用顺序与异常收敛**：`process_message` 调整为 robotKey 解析前置（fail-fast，缺失即 DROP 不调 LLM）→ call_agent → 落库 → 回发；落库与回发阶段异常一律归类 `PermanentConsumerError`（DROP + 告警），该消费者全路径不再产生 RETRY/PEL 滞留。
- **顺带清理**：`_write_conversation` 内联 `import time` 改用已有 `_now_ms`。

## Capabilities

### New Capabilities
- `redis-stream-lifecycle`: Redis Stream 条目生命周期管理 —— 发布 maxlen 上限与消费完成即删（XDEL）。

### Modified Capabilities
- `webhook-agent-consumer`: 「文本回复写入 PG」需求变更 —— user_id 为字符串列并存外部会话 ID；落库先于回发；落库/回发失败按永久失败丢弃；回声任务（gm- 前缀）静默丢弃。
- `send-message-webhook`: 新增回声消息拒收需求 —— messageId 以 gm- 前缀标识的请求在入口短路，返回成功空响应。

## Impact

- **后端修改**：`app/models/conversation.py`（Integer→String(64)）、`alembic/versions/`（新增 migration）、`app/api/endpoints/conversations.py`（入口拒收 + JWT 写入/查询 str 适配）、`app/api/endpoints/chat_ws.py`（WS 续聊归属校验与建壳 str 适配）、`app/repositories/conversation.py`（签名与查询 str）、`consumer/webhook_agent_consumer.py`（回声丢弃 + 换序 + 落库值改 conversation_id + 异常收敛）、`consumer/agent_task_consumer.py`（查询 str 适配）、`utils/producer.py`（publish maxlen）、`consumer/redis_streams_adapter.py`（decoder 携带 message_id + 消费完成 XDEL）。
- **契约兼容**：任务 payload 的 `user_id` 字段保留原语义（senderId，供 agent 使用），落库值改由 `conversation_id` 决定 —— stream 内积压旧任务无需清队列即可被新代码安全消费；protobuf `TaskMessage.user_id`(int64) 不变，仅查询侧转 str。
- **回滚受限**：列改为 varchar 后，若已写入 `R:...` 行则无法降回 int（design 中标注）；应用层可独立回滚。
- **测试**：单测覆盖回声拒收、顺序、异常分类、字符串落库（含 WS 续聊链路）；全量 pytest + 覆盖率 ≥70%。
- **运维**：上线后既有 PEL 死信可重启消费者触发 purge 或手工 XACK 清理；存量 stream 历史由 maxlen 自然修剪。
