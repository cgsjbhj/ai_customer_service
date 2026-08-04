## Why

当前 `POST /conversations/messages/send` 仅支持已认证用户（JWT），外部系统（有机云等）无法直接接入。需要将该端点改造为同时支持内部用户和外部 webhook 调用的统一入口，使有机云企微机器人消息能经客服 Agent 自动回复。

## What Changes

- **send_message 双模式认证**：现有 JWT 认证保持不变，新增基于 `robotKey` 的匿名 webhook 模式，通过消息体中是否存在 `robotKey` 字段自动切换。匿名模式增加 IP 白名单校验。
- **会话映射与刷新**：外部系统的 `conversationId` 通过 Redis 映射到系统 `session_id`（TTL 与 WS 会话超时一致 = 90s），每次消息刷新 TTL。
- **robotKey 配置映射**：`robotKey → (agent_id, send_source, adapter_config)` 的配置化映射，未匹配的记录日志并返回错误。
- **有机云适配器**：适配器模式实现，包含 login（token 缓存 + 自动刷新）和 send_message（401 自动重登重试，最多 3 次）操作。
- **图片消息两段合并**：`contentType=7` 的 `chat.message` 先缓存到 Redis（messageId 为 key，TTL 10min），`message.image` 到达时合并为一条消息推给消费者。消费者下载 pic URL 并上传 COS，登记 file_record。
- **Webhook 消费者**：新消费者消费 webhook 任务，调用 Agent 生成回复，通过适配器发回外部系统。消息写入 PG（按 senderName 匹配 WecomExternalUser.name）。

## Capabilities

### New Capabilities
- `webhook-auth`: robotKey 校验 + IP 白名单的匿名认证模式
- `yjy-adapter`: 有机云适配器 — login 获取 token + send_message 发送消息 + token 过期自动刷新
- `webhook-image-merge`: contentType=7 图片消息的两段式 Redis 缓存合并
- `webhook-agent-consumer`: Webhook 任务消费者 — Agent 回复 + 适配器回发 + PG 持久化

### Modified Capabilities
- `send-message-webhook`: 端点增加匿名模式入口，现有 callback_url 回调逻辑保留但新增适配器回发优先

## Impact

- **端点**: `app/api/endpoints/conversations.py` — send_message 函数改造为双模式
- **新增**: `app/adapters/` 包 — 适配器抽象基类 + 有机云实现
- **新增**: `consumer/webhook_agent_consumer.py` — Webhook 消费者
- **新增**: `app/schemas/webhook.py` — Webhook 请求 Schema
- **新增**: `app/services/webhook_service.py` — robotKey 映射 + 会话管理
- **新增**: `app/core/webhook_config.py` — robotKey 映射配置
- **配置**: `app/core/config.py` — IP 白名单 + webhook 配置项
- **Redis**: 新增 session 映射 key、图片缓存 key、适配器 token 缓存 key
- **DB**: webhook 消息写入 Conversation 表，使用 WecomExternalUser.name 匹配用户
