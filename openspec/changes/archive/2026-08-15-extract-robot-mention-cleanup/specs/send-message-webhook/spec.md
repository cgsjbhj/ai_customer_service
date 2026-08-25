## ADDED Requirements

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
