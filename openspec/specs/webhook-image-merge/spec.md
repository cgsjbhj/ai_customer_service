# webhook-image-merge Specification

## Purpose
处理 webhook 图片消息的两段式接收机制：第一阶段缓存消息体，第二阶段合并 pic URL 后发布完整任务。

## Requirements
### Requirement: 图片消息第一阶段缓存
当 `type="chat.message"` 且 `contentType=7` 时，系统 SHALL 将消息体缓存到 Redis key `webhook:image:{messageId}`，TTL 为 10 分钟。此阶段 SHALL 不发布任务到消费者。

#### Scenario: 缓存图片消息第一阶段
- **WHEN** 收到 `type=chat.message` 且 `contentType=7` 的请求
- **THEN** 将完整消息体写入 Redis key `webhook:image:{messageId}`，TTL=600 秒
- **AND** 不发布任何任务，返回成功响应

### Requirement: 图片消息第二阶段合并
当 `type="message.image"` 且 `contentType=7` 时，系统 SHALL 从 Redis key `webhook:image:{messageId}` 读取第一阶段缓存。若缓存存在，SHALL 将两阶段消息合并为一条（提取 pic 字段附加到第一阶段消息体），删除 Redis 缓存，发布合并后的任务到 `webhook_task_stream`。若缓存不存在（已过期），SHALL 记录日志并仅基于当前消息独立发布任务。

#### Scenario: 两阶段合并成功
- **WHEN** 收到 `type=message.image` 且 `contentType=7` 的请求，Redis 中存在对应 messageId 的缓存
- **THEN** 读取缓存消息体，将 `pic` 字段合并到消息体中
- **AND** 删除 Redis key `webhook:image:{messageId}`
- **AND** 发布合并后的 webhook 任务到 `webhook_task_stream`

#### Scenario: 缓存已过期独立处理
- **WHEN** 收到 `type=message.image` 但 Redis 中对应 messageId 缓存不存在（超过 10min 已过期）
- **THEN** 记录 WARNING 日志（含 messageId）
- **AND** 基于当前 `message.image` 消息独立构造任务并发布
