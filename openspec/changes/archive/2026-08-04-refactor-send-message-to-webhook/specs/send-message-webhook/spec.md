## MODIFIED Requirements

### Requirement: send_message 接受 callback_url
`POST /conversations/messages/send` 请求体 SHALL 接受可选 `callback_url` 字段。该字段 SHALL 随任务载荷传递给消费者。**新增**: 当请求处于 webhook 模式（含 `robotKey`）时，callback_url 字段忽略——回复通过适配器回发而非 HTTP 回调。

#### Scenario: 携带 callback_url 发送（JWT 模式）
- **WHEN** 外部系统 `POST /conversations/messages/send` 且请求体含 `callback_url`，不含 `robotKey`
- **THEN** 任务载荷携带 `callback_url` 发布到 `task_stream`（现有行为不变）

#### Scenario: 不携带 callback_url 发送（JWT 模式）
- **WHEN** 请求体不含 `callback_url` 也不含 `robotKey`
- **THEN** 任务载荷中 `callback_url` 为空，行为与现状一致（仅落库）

#### Scenario: Webhook 模式忽略 callback_url
- **WHEN** 请求体含 `robotKey`（webhook 模式），无论是否携带 `callback_url`
- **THEN** callback_url 被忽略，回复通过适配器回发

### Requirement: 消费者 webhook 回调
消费者补全 answer 后，若任务携带 `callback_url`，SHALL 向该 URL 发起 HTTP POST 回调。回调失败 SHALL 仅记日志并重试（不阻塞 Stream 消费）。**新增**: 此行为仅适用于 `task_stream` 的 protobuf 任务；`webhook_task_stream` 的回复通过适配器发送，不走此回调。

#### Scenario: 补全后回调成功
- **WHEN** `AgentTaskConsumer` 完成 `call_agent` 并补全 answer，且任务携带 `callback_url`
- **THEN** 消费者向 `callback_url` 发起 POST，请求体含完整回答数据

#### Scenario: Webhook 任务走适配器不回 HTTP 回调
- **WHEN** `WebhookAgentConsumer` 完成 `call_agent`
- **THEN** 不检查 `callback_url`，始终通过适配器发送回复

## ADDED Requirements

### Requirement: send_message Webhook 模式
`POST /conversations/messages/send` SHALL 支持 webhook 匿名模式。当请求体包含 `robotKey` 时，系统 SHALL 执行 IP 白名单校验、robotKey 映射查找、会话映射刷新、用户匹配，最后将任务发布到 `webhook_task_stream`（非 `task_stream`）。

#### Scenario: Webhook 模式完整流程
- **WHEN** 请求体含 `robotKey`，IP 在白名单内，robotKey 映射命中
- **THEN** 1) 校验 IP 白名单 → 2) 查找 robotKey 映射 → 3) 刷新 session 映射 → 4) 匹配用户 → 5) 发布 JSON 任务到 `webhook_task_stream`
- **AND** 返回成功响应（不返回 MessagePair，仅确认已接收）

#### Scenario: Webhook 模式不写 PG（端点层）
- **WHEN** Webhook 模式接收消息
- **THEN** 端点层不创建 Conversation 记录，由消费者完成 PG 写入
