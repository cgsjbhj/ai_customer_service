# send-message-webhook Specification

## Purpose
外部系统经 `POST /conversations/messages/send` 发起的异步对话回答，通过消费者补全后的 webhook 回调 URL 获取结果（替代被移除的 `/conversations/messages/poll` 轮询读取未读缓存机制）。
## Requirements
### Requirement: send_message 接受 callback_url
`POST /conversations/messages/send` 请求体 SHALL 接受可选 `callback_url` 字段。该字段 SHALL 随任务载荷（protobuf `TaskMessage`）传递给消费者。当请求处于 webhook 模式（含 `robotKey`）时，callback_url 字段忽略——回复通过适配器回发而非 HTTP 回调。

#### Scenario: 携带 callback_url 发送（JWT 模式）
- **WHEN** 外部系统 `POST /conversations/messages/send` 且请求体含 `callback_url`，不含 `robotKey`
- **THEN** 任务载荷（protobuf）携带 `callback_url` 发布到 `task_stream`

#### Scenario: 不携带 callback_url 发送（JWT 模式）
- **WHEN** 请求体不含 `callback_url` 也不含 `robotKey`
- **THEN** 任务载荷中 `callback_url` 为空，行为与现状一致（仅落库）

#### Scenario: Webhook 模式忽略 callback_url
- **WHEN** 请求体含 `robotKey`（webhook 模式），无论是否携带 `callback_url`
- **THEN** callback_url 被忽略，回复通过适配器回发

### Requirement: 消费者 webhook 回调
消费者补全 answer 后，若任务携带 `callback_url`，SHALL 向该 URL 发起 HTTP POST 回调，请求体携带回答数据（含 `session_id`/`question_seq_id`/`answer`/`answer_at`/`duration_ms` 等）。回调失败 SHALL 仅记日志并重试（不阻塞 Stream 消费）。此行为仅适用于 `task_stream` 的 protobuf 任务；`webhook_task_stream` 的回复通过适配器发送，不走此回调。

#### Scenario: 补全后回调成功
- **WHEN** 消费者完成 `call_agent` 并补全 answer，且任务携带 `callback_url`
- **THEN** 消费者向 `callback_url` 发起 POST，请求体含完整回答数据

#### Scenario: 无 callback_url 不回调
- **WHEN** 任务不含 `callback_url`
- **THEN** 消费者仅落库，不发起回调

#### Scenario: 回调目标不可达
- **WHEN** 回调目标 URL 不可达或返回非 2xx
- **THEN** 消费者按重试策略重试，最终失败仅记日志，不阻塞后续任务消费

#### Scenario: Webhook 任务走适配器不回 HTTP 回调
- **WHEN** `WebhookAgentConsumer` 完成 `call_agent`
- **THEN** 不检查 `callback_url`，始终通过适配器发送回复


### Requirement: send_message Webhook 模式
`POST /conversations/messages/send` SHALL 支持 webhook 匿名模式。当请求体包含 `robotKey` 时，系统 SHALL 执行 IP 白名单校验、robotKey 映射查找、会话映射解析（含刷新）、用户匹配，最后将任务发布到 `webhook_task_stream`（非 `task_stream`）。

会话映射（`conversationId → session_id`）的 TTL SHALL 为 600 秒（10 分钟）。映射解析 SHALL 原子完成"命中则续期并返回既有 session_id / 未命中则创建新映射"：同一 conversationId 的并发请求 SHALL 解析为相同 session_id；映射已过期后 MUST NOT 复活旧 session_id，SHALL 创建新映射。映射解析失败（基础设施不可用）时 SHALL 请求失败返回非 2xx（交由外部平台重推），MUST NOT 降级为非原子解析。

#### Scenario: Webhook 模式完整流程
- **WHEN** 请求体含 `robotKey`，IP 在白名单内，robotKey 映射命中
- **THEN** 1) 校验 IP 白名单 → 2) 查找 robotKey 映射 → 3) 原子解析 session 映射（命中续期/未命中创建）→ 4) 匹配用户 → 5) 发布 JSON 任务到 `webhook_task_stream`
- **AND** 返回成功响应（不返回 MessagePair，仅确认已接收）

#### Scenario: Webhook 模式不写 PG（端点层）
- **WHEN** Webhook 模式接收消息
- **THEN** 端点层不创建 Conversation 记录，由消费者完成 PG 写入

#### Scenario: 映射命中续期
- **WHEN** 同一 conversationId 在映射 TTL（600 秒）内再次收到消息
- **THEN** 返回既有 session_id，映射 TTL 自该次消息起重新计为 600 秒

#### Scenario: 映射过期新建（不复活）
- **WHEN** 同一 conversationId 距上一条消息超过 600 秒
- **THEN** 创建新 session_id 并建新映射（TTL 600 秒），旧 session_id MUST NOT 被复用

#### Scenario: 并发首条消息不裂会话
- **WHEN** 同一 conversationId 的多条消息并发到达且映射不存在
- **THEN** 全部请求解析为相同的 session_id（仅首条创建映射，其余命中）

#### Scenario: 映射解析失败快速失败
- **WHEN** 会话映射存储不可用导致原子解析失败
- **THEN** 请求返回非 2xx，MUST NOT 发布任务，MUST NOT 以非原子方式降级解析

### Requirement: webhook 模式发布任务前剥离 @机器人名

当 `send_message` 处于 webhook 模式（含 `robotKey`）且消息为群聊时，系统 SHALL 在发布任务到 `webhook_task_stream` 之前，按当前 robotKey 对应的机器人名剥离消息内容开头的 `@机器人名` 前缀。

#### Scenario: 群聊带 @ 消息剥离后发布

- **WHEN** webhook 模式收到群聊消息，内容为 `@客服小助手 你好`，robotKey 对应机器人名为 `客服小助手`
- **THEN** 系统以剥离后的内容 `你好` 发布任务到 `webhook_task_stream`

#### Scenario: 单聊消息不剥离

- **WHEN** webhook 模式收到单聊消息，内容为 `@客服小助手 你好`
- **THEN** 系统以原内容发布任务，不做剥离

#### Scenario: 剥离后为空则不发任务

- **WHEN** webhook 模式收到群聊消息，内容仅 `@客服小助手`（剥离后为空）
- **THEN** 系统不发布任务，返回成功响应（与图片合并第一阶段短路语义一致）

### Requirement: webhook 任务携带 client 来源标记并落库

当 `send_message` 处于 webhook 模式（含 `robotKey`）时，系统 SHALL 在发布任务时携带当前 robotKey 对应的 `client` 来源标记，消费者落库时将 `client` 写入会话的 `client` 列。

#### Scenario: webhook 会话落库带 client

- **WHEN** webhook 模式收到消息，robotKey 对应 `client` 为 `yjy_wework`，且该会话首次落库
- **THEN** 消费者创建的会话 `client` 列为 `yjy_wework`

#### Scenario: 未配置 client 时默认空

- **WHEN** robotKey 未配置 `client`
- **THEN** 落库会话的 `client` 列为空字符串

### Requirement: webhook 入口拒收回声消息
webhook 端点 SHALL 拒收本系统机器人自身消息的回推：请求 `messageId` 以 `gm-` 为前缀（该前缀由本系统发送适配器生成，随消息被外部平台原样回带）时，SHALL 在责任链执行前记录 warning 日志并以成功空响应（HTTP 200 + 空消息对）短路返回；MUST NOT 发布任务，MUST NOT 返回非 2xx 状态（避免外部平台重推）。

#### Scenario: 回声请求入口短路
- **WHEN** webhook 请求的 messageId 以 `gm-` 为前缀
- **THEN** 记录 warning 日志后返回 200 空消息对
- **AND** 不执行图片合并/@剥离/发布等任何 stage，不产生新任务

#### Scenario: 正常请求不受影响
- **WHEN** webhook 请求的 messageId 为外部平台原生格式（如 `ww2026…`）
- **THEN** 正常进入责任链处理

## Removed

### 消息轮询接口 `/conversations/messages/poll`
**移除原因**: WebSocket 实时推送替代轮询；外部系统的异步回答改由 webhook 回调获取，轮询接口不再有消费方。
**迁移说明**: 前端移除 `pollMessages` 调用与 5 秒轮询定时器，改用 WebSocket；外部系统改用 `send_message` 的 `callback_url` webhook 获取异步回答。
