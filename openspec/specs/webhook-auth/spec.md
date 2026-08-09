# webhook-auth Specification

## Purpose
Webhook 匿名模式的认证与授权流程，包括 IP 白名单校验、robotKey 映射查找、会话映射管理及用户身份匹配。

## Requirements
### Requirement: Webhook 匿名模式识别
`POST /conversations/messages/send` SHALL 通过请求体中是否存在 `robotKey` 字段自动区分认证模式。当 `robotKey` 存在时，SHALL 跳过 JWT 认证进入 webhook 匿名模式；当 `robotKey` 不存在时，SHALL 保持现有 JWT 认证流程不变。

#### Scenario: robotKey 存在走匿名模式
- **WHEN** 请求体包含 `robotKey` 字段且值非空
- **THEN** 跳过 `get_current_user` JWT 认证，进入 webhook 处理流程

#### Scenario: robotKey 不存在走 JWT 模式
- **WHEN** 请求体不包含 `robotKey` 字段
- **THEN** 按现有逻辑执行 `get_current_user` JWT 认证

### Requirement: IP 白名单校验
Webhook 模式下，系统 SHALL 校验请求来源 IP 是否在 `WEBHOOK_IP_WHITELIST` 列表中。不在白名单内的请求 SHALL 返回错误。白名单为空时 SHALL 跳过校验。

#### Scenario: IP 在白名单内
- **WHEN** webhook 模式且 `request.client.host` 在 `WEBHOOK_IP_WHITELIST` 中
- **THEN** IP 校验通过，继续后续处理

#### Scenario: IP 不在白名单内
- **WHEN** webhook 模式且 `request.client.host` 不在白名单中
- **THEN** 返回 `ErrorCode.FORBIDDEN` 错误，不处理消息

#### Scenario: 白名单为空跳过校验
- **WHEN** `WEBHOOK_IP_WHITELIST` 为空列表
- **THEN** 跳过 IP 校验，继续后续处理

### Requirement: robotKey 映射校验
Webhook 模式下，系统 SHALL 根据 `robotKey` 查找映射配置（agent_id、send_source、适配器凭证）。映射未命中时 SHALL 记录日志并返回"未定义的接入源"错误。

#### Scenario: robotKey 映射命中
- **WHEN** `robotKey` 在 `WEBHOOK_ROBOT_CONFIG` 中存在
- **THEN** 提取对应的 agent_id、send_source 及适配器配置，继续处理

#### Scenario: robotKey 映射未命中
- **WHEN** `robotKey` 不在配置中
- **THEN** 记录 WARNING 日志（含 robotKey 值），返回 `ErrorCode.INVALID_REQUEST` 错误，消息"未定义的接入源"

### Requirement: 会话映射与刷新
Webhook 模式下，系统 SHALL 使用 `conversationId` 通过 Redis 映射到系统 `session_id`。首次消息 SHALL 创建新 `session_id` 并写入 Redis 映射（TTL=90s）。每次消息 SHALL 刷新映射 TTL。

#### Scenario: 首次消息创建会话映射
- **WHEN** `conversationId` 在 Redis 中不存在映射
- **THEN** 生成新 UUID 作为 `session_id`，写入 Redis key `webhook:session:{conversationId}`，TTL=90s

#### Scenario: 已有会话刷新映射
- **WHEN** `conversationId` 在 Redis 中已有映射
- **THEN** 读取现有 `session_id`，刷新 key 的 TTL 为 90s

### Requirement: 用户身份匹配
Webhook 模式下，系统 SHALL 根据 `senderName` 在 `wecom_external_users` 表中按 name 字段匹配用户。匹配成功时 SHALL 使用关联的用户身份写入会话；匹配失败时 SHALL 用 `user_id=0` 作为外部用户标识。

#### Scenario: senderName 匹配成功
- **WHEN** `senderName` 在 `wecom_external_users` 中存在（name 匹配且 `is_deleted=0`）
- **THEN** 后续会话写入使用该 WecomExternalUser 对应的身份信息

#### Scenario: senderName 匹配失败
- **WHEN** `senderName` 在 `wecom_external_users` 中不存在
- **THEN** 使用 `user_id=0` 和 `senderName` 写入会话，记录 WARNING 日志

### Requirement: Webhook 任务发布
Webhook 模式下，系统 SHALL 将处理后的消息以 JSON 格式发布到独立的 `webhook_task_stream`。任务载荷 SHALL 包含 session_id、agent_id、robot_key、send_source、conversation_id、content 等字段。

#### Scenario: 文本消息发布
- **WHEN** contentType 为 1 或 2（文本消息）
- **THEN** 构造 webhook 任务载荷并发布到 `webhook_task_stream`

#### Scenario: 图片消息（合并后）发布
- **WHEN** contentType=7 的图片消息已完成两段合并
- **THEN** 构造包含 pic（图片 URL）的 webhook 任务载荷并发布到 `webhook_task_stream`
