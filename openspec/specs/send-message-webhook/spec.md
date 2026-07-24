# send-message-webhook Specification

## Purpose
外部系统经 `POST /conversations/messages/send` 发起的异步对话回答，通过消费者补全后的 webhook 回调 URL 获取结果（替代被移除的 `/conversations/messages/poll` 轮询读取未读缓存机制）。

## Requirements
### Requirement: send_message 接受 callback_url
`POST /conversations/messages/send` 请求体 SHALL 接受可选 `callback_url` 字段。该字段 SHALL 随任务载荷（protobuf `TaskMessage`）传递给消费者。

#### Scenario: 携带 callback_url 发送
- **WHEN** 外部系统 `POST /conversations/messages/send` 且请求体含 `callback_url`
- **THEN** 任务载荷（protobuf）携带 `callback_url` 发布到 `task_stream`

#### Scenario: 不携带 callback_url 发送
- **WHEN** 请求体不含 `callback_url`
- **THEN** 任务载荷中 `callback_url` 为空，行为与现状一致（仅落库）

### Requirement: 消费者 webhook 回调
消费者补全 answer 后，若任务携带 `callback_url`，SHALL 向该 URL 发起 HTTP POST 回调，请求体携带回答数据（含 `session_id`/`question_seq_id`/`answer`/`answer_at`/`duration_ms` 等）。回调失败 SHALL 仅记日志并重试（不阻塞 Stream 消费）。

#### Scenario: 补全后回调成功
- **WHEN** 消费者完成 `call_agent` 并补全 answer，且任务携带 `callback_url`
- **THEN** 消费者向 `callback_url` 发起 POST，请求体含完整回答数据

#### Scenario: 无 callback_url 不回调
- **WHEN** 任务不含 `callback_url`
- **THEN** 消费者仅落库，不发起回调

#### Scenario: 回调目标不可达
- **WHEN** 回调目标 URL 不可达或返回非 2xx
- **THEN** 消费者按重试策略重试，最终失败仅记日志，不阻塞后续任务消费

## Removed

### 消息轮询接口 `/conversations/messages/poll`
**移除原因**: WebSocket 实时推送替代轮询；外部系统的异步回答改由 webhook 回调获取，轮询接口不再有消费方。
**迁移说明**: 前端移除 `pollMessages` 调用与 5 秒轮询定时器，改用 WebSocket；外部系统改用 `send_message` 的 `callback_url` webhook 获取异步回答。
