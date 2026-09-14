## MODIFIED Requirements

### Requirement: 文本回复写入 PG
消费者 SHALL 将 Agent 回复写入 `Conversation` 表的 `messages_json`。若 session_id 对应的会话不存在，SHALL 自动创建新会话（title 取自 content 前 10 字）。`conversations.user_id` 列 SHALL 为字符串类型：webhook 模式 SHALL 写入外部会话 ID（`conversation_id`）原值（如 `R:10742606173158961`，群会话维度归属）；JWT 模式 SHALL 写入 `str(users.id)`。落库值由消费者从任务的 `conversation_id` 字段决定，MUST NOT 使用任务载荷的 `user_id`（senderId）。

落库 SHALL 先于向外部系统回发：消费者 SHALL 在 Agent 回复成功持久化之后才调用适配器回发。落库或回发阶段发生异常时，消费者 SHALL 按永久失败处理（丢弃当前消息并记录 error 日志），MUST NOT 将消息留待重试（本消费者全路径不产生 RETRY/PEL 滞留）。

消费者 SHALL 丢弃回声任务：任务的 `message_id` 以 `gm-` 为前缀（本系统机器人发出消息的回推）时，SHALL 记录 warning 后直接完成（不调用 LLM、不回发、不落库）。

#### Scenario: 已有会话追加消息
- **WHEN** session_id 对应的 Conversation 已存在
- **THEN** 在 `messages_json` 追加新的消息对（question/answer），更新 updated_at

#### Scenario: 新会话自动创建
- **WHEN** session_id 对应的 Conversation 不存在
- **THEN** 创建新 Conversation 记录（title=content[:10]），user_id 写入 conversation_id 原值，追加首条消息对

#### Scenario: 外部会话 ID 字符串落库
- **WHEN** webhook 任务的 conversation_id 为 `R:10742606173158961` 且载荷 user_id 为 64 位 senderId
- **THEN** 会话 user_id 落库为 `R:10742606173158961`，不使用载荷 user_id，不产生数值溢出

#### Scenario: 落库失败不回发
- **WHEN** Agent 回复生成后、写入 PG 阶段抛出异常
- **THEN** 消息按永久失败丢弃并记录 error 日志
- **AND** 不向外部系统回发该回复
- **AND** 消息不滞留待重试队列（PEL）

#### Scenario: 落库成功后回发
- **WHEN** Agent 回复已成功写入 PG
- **THEN** 消费者调用适配器将回复回发到外部系统

#### Scenario: 回声任务丢弃
- **WHEN** 任务 message_id 以 `gm-` 为前缀（机器人自身消息被有机云回推）
- **THEN** 记录 warning 日志后直接正常完成
- **AND** 不调用 LLM、不回发、不落库

### Requirement: Agent 回复通过适配器回发
消费者 SHALL 在调用 LLM 前完成 robotKey 的适配器配置解析：解析失败时 SHALL 记录 warning 日志并按永久失败丢弃（MUST NOT 调用 LLM）。回复成功落库后，消费者 SHALL 调用适配器将回复发回外部系统。回发调用返回业务失败（HTTP 成功但业务码非成功）时，SHALL 记录 error 日志，消息按成功终态确认（已落库数据保留，MUST NOT 重试、MUST NOT 回滚落库）。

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
