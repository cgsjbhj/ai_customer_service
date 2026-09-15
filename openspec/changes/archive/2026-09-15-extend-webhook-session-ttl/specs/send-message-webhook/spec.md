## MODIFIED Requirements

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
