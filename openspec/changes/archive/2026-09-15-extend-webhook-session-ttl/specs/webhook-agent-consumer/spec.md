## ADDED Requirements

### Requirement: webhook 会话并发写入安全
消费者并发落库同一会话时 SHALL 保证不丢回复、不丢消息：已存在会话的追加 SHALL 以行锁（SELECT ... FOR UPDATE）串行化，防止 `messages_json` 读-改-写丢失更新；并发首条消息创建会话撞 `session_id` 唯一约束时，SHALL 回退为重查该会话并追加本条消息对（MUST NOT 因唯一约束冲突按永久失败丢弃——该场景 LLM 已调用完成，DROP 后消息被 XDEL 永不重投，用户将永远收不到回复）。

#### Scenario: 并发首条消息不丢回复
- **WHEN** 同一群（同 session_id）的两条消息并发消费且会话行尚不存在
- **THEN** 后插入方撞唯一约束后重查会话并追加本条消息对，两条消息对全部落库、两条回复均送达

#### Scenario: 并发追加不丢更新
- **WHEN** 同一会话行的消息对被多个消费者并发追加
- **THEN** 行锁串行化追加，每条消息对均保留，question_seq_id 单调不重复

## MODIFIED Requirements

### Requirement: Agent 回复通过适配器回发
消费者 SHALL 在调用 LLM 前完成 robotKey 的适配器配置解析：解析失败时 SHALL 记录 warning 日志并按永久失败丢弃（MUST NOT 调用 LLM）。回复成功落库后，消费者 SHALL 调用适配器将回复发回外部系统。回发调用返回业务失败（HTTP 成功但业务码非成功）时，SHALL 记录 error 日志，消息按成功终态确认（已落库数据保留，MUST NOT 重试、MUST NOT 回滚落库）。

回发完成后（回发成功与回发业务失败两条路径均 SHALL 覆盖），消费者 SHALL 刷新该任务 conversationId 对应的会话映射 TTL（重置为 600 秒）：刷新仅对现存映射续期，映射已过期时 MUST NOT 重建；刷新发生异常时 SHALL 仅记录日志，MUST NOT 影响消息终态（MUST NOT 因此重试——落库与回发已完成，重试会导致重复落库重复回发）。回发阶段抛出异常（走永久失败丢弃）时无需刷新。

#### Scenario: send_source=1 使用有机云适配器
- **WHEN** 任务中 `send_source=1`
- **THEN** 获取 `YJYAdapter` 实例，调用 `send_message()` 发送 Agent 回复到有机云

#### Scenario: robotKey 解析失败前置丢弃
- **WHEN** 任务中 robotKey 解析不到适配器配置
- **THEN** 记录 warning 日志，标记消息为永久失败（DROP）
- **AND** 不调用 LLM、不落库、不回发

#### Scenario: 回发业务失败但已落库
- **WHEN** 回发调用返回业务失败（HTTP 成功但业务码非成功，如 token 无效）
- **THEN** 记录 error 日志，消息按成功终态确认
- **AND** 已落库的问答记录保留，不重试、不回滚

#### Scenario: 回发成功后刷新会话映射 TTL
- **WHEN** 适配器回发成功
- **THEN** 该 conversationId 的会话映射 TTL 重置为 600 秒
- **AND** 消息按成功终态确认

#### Scenario: 回发业务失败仍刷新会话映射 TTL
- **WHEN** 回发返回业务失败（消息按成功终态确认）
- **THEN** 该 conversationId 的会话映射 TTL 仍重置为 600 秒（回复已落库，用户可能追问）

#### Scenario: 刷新时映射已过期不重建
- **WHEN** 消费者执行 TTL 刷新时该 conversationId 的映射已过期不存在
- **THEN** 不重建映射，仅记录结果日志

#### Scenario: 刷新异常不影响消费终态
- **WHEN** TTL 刷新调用抛出异常（如 Redis 不可用）
- **THEN** 仅记录 error 日志，消息仍按成功终态确认
- **AND** MUST NOT 触发消息重试（避免重复落库重复回发）
