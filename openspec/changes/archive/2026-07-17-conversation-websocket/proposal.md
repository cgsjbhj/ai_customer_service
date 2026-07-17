## Why

现有对话消息获取依赖前端每 5 秒轮询 `/conversations/messages/poll` 拉取异步补全的回答，存在三大问题：① **延迟高**（最坏 5 秒才感知到回答）；② **空请求多**（无新消息时仍定时打后端）；③ **体验差**（"思考中"占位与真实回答切换生硬）。

将前端对话通道迁移到 WebSocket 实时推送，并在帧序列化上采用 msgpack 二进制格式，可显著降低延迟、减少无效请求、提升打字机式回复体验。同时清理 poll 接口，外部系统的异步回答改由 webhook 回调获取。

## What Changes

- **新增 WebSocket 对话端点**（`/ws/chat`，msgpack 二进制帧），承担前端实时对话全生命周期
- **新增 WS 鉴权状态机**：连接后首条消息携带 JWT 鉴权，通过后标记 `AUTHENTICATED`；失败则回 `auth_fail` 并关闭连接，前端跳转登录页
- **新增统一响应信封** `{type, code, msg, data, v}`，与现有 HTTP `ApiResponse{code,msg,data}` 心智完全对齐
- **新增懒持久化 session_id**：session_id 由后端生成，第 2 条消息时生成并落库（含第 1 条），仅发 1 条就断开的对话不进会话列表
- **新增 persist_stream + 持久化消费者**：第 3 条及以后的消息异步追加落库（行锁防丢失更新，PEL 重试，进程崩溃不丢）
- **新增应用层 ping/pong 心跳**：客户端 30s 发 ping，服务端 90s 无消息判定半开连接并关闭
- **新增 send_message webhook 回调**：外部系统经 HTTP `send_message` 发起的异步回答，由消费者补全后 POST 回调 `callback_url`（替代被移除的 poll）
- **新增依赖**：后端 `msgpack`、前端 `@msgpack/msgpack`
- **BREAKING 移除** `/conversations/messages/poll` 接口及前端 `pollMessages` 调用与 5 秒轮询逻辑
- `send_message` HTTP 端点保留（仅外部系统使用），请求体新增 `callback_url` 字段

## Capabilities

### New Capabilities

- `conversation-websocket`: 前端 WebSocket 实时对话通道。覆盖 msgpack 二进制帧信封、鉴权状态机、统一响应信封、懒持久化 session_id、persist_stream 异步追加、应用层心跳保活
- `send-message-webhook`: 外部系统经 `send_message` 发起的异步对话回答，通过消费者补全后的 webhook 回调 URL 获取结果（替代被移除的 poll 轮询读取未读缓存机制）

### Modified Capabilities

（无现有 specs，本次全部为新增 capability）

## Impact

- **后端**：新增 WS endpoint（免全局认证、消息体鉴权）、persist_stream 消费者、msgpack 协议层、欢迎语 settings 常量、`send_message` 增加 `callback_url` 及 protobuf 字段；删除 `poll_messages` 端点与 `_poll_from_unread`
- **前端**：新增 `useChatWs` composable 与 `@msgpack/msgpack` 依赖；`ConversationTestView` 改用 WS 收发；移除 `pollMessages` 与轮询定时器
- **协议**：`proto/task_message.proto` 新增 `callback_url` 字段
- **依赖**：`backend/pyproject.toml` +msgpack；`frontend/package.json` +@msgpack/msgpack
- **测试**：后端 WS 端点（鉴权成功/失败、欢迎语、消息往返、懒持久化、心跳）+ 消费者 webhook 集成测试；前端 `useChatWs` 单元测试
