# conversation-websocket Specification

## Purpose
对话 WebSocket 实时通道 — msgpack 二进制帧、消息体鉴权状态机、懒持久化 session_id、persist_stream 异步追加、应用层心跳保活。前端对话从 HTTP 轮询迁移到 WebSocket 实时推送，外部系统异步回答改由 webhook 获取。

## Requirements
### Requirement: WebSocket 连接建立
系统 SHALL 提供 WebSocket 端点 `/ws/chat`，客户端与服务端通过 msgpack 编码的二进制帧通信。该端点 MUST 免于全局 HTTP 认证依赖（鉴权在消息体内完成）。

#### Scenario: 成功建立连接
- **WHEN** 客户端发起 WebSocket 连接到 `/ws/chat`
- **THEN** 服务端接受连接并进入 `UNAUTHENTICATED` 状态，此状态下仅接受 `auth` 帧

### Requirement: 鉴权状态机
系统 SHALL 要求连接后的首条 `auth` 帧完成鉴权。`UNAUTHENTICATED` 状态下收到非 `auth` 帧 MUST 被拒绝且不调用 agent。鉴权失败时服务端 MUST 发送失败响应后关闭连接。

#### Scenario: 鉴权成功
- **WHEN** 客户端发送 `{type:"auth", token:"<有效JWT>", v:1}`
- **THEN** 服务端校验 token 通过，发送 `{type:"auth", code:0, msg:"ok", data:{welcome}, v:1}`，状态转为 `AUTHENTICATED`

#### Scenario: 鉴权失败
- **WHEN** 客户端发送的 token 过期或无效
- **THEN** 服务端发送 `{type:"auth", code:<ErrorCode.UNAUTHORIZED>, msg:"...", data:null, v:1}`，随后关闭连接

#### Scenario: 未鉴权发送业务消息被拒绝
- **WHEN** `UNAUTHENTICATED` 状态下客户端发送 `message` 帧
- **THEN** 服务端拒绝处理，不调用 agent

### Requirement: 统一 msgpack 响应信封
所有服务端→客户端消息 SHALL 采用 `{type, code, msg, data, v}` 信封并以 msgpack 编码为二进制帧（`send_bytes`）。`code=0` 表示成功，非 0 取 `core/constants.py:ErrorCode`；失败时 `data=null`。

#### Scenario: 成功响应结构
- **WHEN** 服务端返回任意成功结果
- **THEN** 帧为 msgpack map，含 `type`/`code`/`msg`/`data`/`v` 五个字段，`code=0`

#### Scenario: 失败响应结构
- **WHEN** 服务端返回失败
- **THEN** `code` 为对应 `ErrorCode`，`data=null`

### Requirement: 鉴权成功返回欢迎语
鉴权通过后服务端 SHALL 返回配置的欢迎语（取自 `settings.WELCOME_MESSAGE`）。

#### Scenario: 新建会话鉴权
- **WHEN** `auth` 帧不带 `session_id` 且鉴权通过
- **THEN** 响应 `data` 含 `welcome`，不含 `session_id`

#### Scenario: 续聊会话鉴权
- **WHEN** `auth` 帧带 `session_id` 且该会话属于当前用户
- **THEN** 响应 `data` 含 `welcome` 与回显的 `session_id`

### Requirement: 懒持久化 session_id 生成
`session_id` SHALL 由后端生成，仅在收到第 2 条消息时生成并落库（含第 1 条消息对）。第 1 条消息的回复 MUST 不含 `session_id`，其消息对仅在连接内存中保留。

#### Scenario: 第 1 条消息无 session_id
- **WHEN** 已鉴权连接收到第 1 条 `message`
- **THEN** 调 `call_agent` 返回 `reply`，`reply.data` 不含 `session_id`，消息对仅在内存

#### Scenario: 第 2 条消息生成 session_id
- **WHEN** 连接收到第 2 条 `message`
- **THEN** 生成 `session_id`（uuid4），`reply.data` 含 `session_id`，会话壳（含第 1+2 条）同步落库

#### Scenario: 仅发 1 条不进会话列表
- **WHEN** 连接仅发 1 条消息后断开
- **THEN** 该对话不持久化，不出现在会话列表中

### Requirement: 消息发送与回复
客户端 `message` 帧 SHALL 触发 `call_agent` 并返回 `reply` 帧。`reply.data` 字段 SHALL 与 HTTP `MessagePair` 对齐（含 `msg_id`/`question_seq_id`/`question`/`question_at`/`answer_seq_id`/`answer`/`answer_at`/`duration_ms`/`session_id`）。`msg_id` SHALL 原样回传以配对请求与回复。

#### Scenario: 正常消息往返
- **WHEN** 客户端发送 `{type:"message", content:"...", msg_id:"...", v:1}`
- **THEN** 服务端调 `call_agent`，返回 `{type:"reply", code:0, data:{msg_id:<回传>, question_seq_id, question, question_at, answer_seq_id, answer, answer_at, duration_ms, session_id?}, v:1}`

### Requirement: 会话壳同步建立
第 2 条消息生成 `session_id` 时，系统 SHALL 同步创建 Conversation 记录（含第 1+2 条消息）后再推送 `reply`，保证会话列表读己写一致。

#### Scenario: 会话列表即时可见
- **WHEN** 第 2 条消息处理完成
- **THEN** Conversation 记录已同步落库，HTTP `POST /conversations/list` 能立即查到该会话

### Requirement: 消息异步持久化
第 3 条及以后的消息 SHALL 通过 `persist_stream` 异步追加落库，不阻塞 `reply` 推送。持久化消费者 SHALL 用 `SELECT ... FOR UPDATE` 行锁串行化追加以防丢失更新。`persist_stream` 消息 SHALL 支持 PEL 重试，进程崩溃不丢消息。

#### Scenario: 第 3 条消息异步落库
- **WHEN** 连接收到第 3 条及以后 `message`
- **THEN** `reply` 立即推送（不等落库），追加任务发布到 `persist_stream` 由消费者行锁追加落库

#### Scenario: 进程崩溃不丢消息
- **WHEN** WS 进程在发布 persist 任务后崩溃
- **THEN** 持久化消费者仍从 `persist_stream` 消费并落库（PEL 重试）

### Requirement: 续聊历史会话
`auth` 帧可选携带 `session_id` 续聊历史会话。系统 SHALL 校验该会话属于当前用户，通过后绑定该 `session_id` 并跳过懒持久化（会话已存在）。

#### Scenario: 续聊校验通过
- **WHEN** `auth` 带 `session_id` 且会话属于当前用户
- **THEN** 绑定该会话，后续消息直接追加落库，跳过懒持久化

#### Scenario: 续聊会话不属于用户
- **WHEN** `auth` 带 `session_id` 但会话不属于当前用户
- **THEN** 鉴权失败（`code=UNAUTHORIZED`）并关闭连接

### Requirement: 应用层心跳保活
系统 SHALL 支持应用层 `ping`/`pong` 心跳。客户端发送 `{type:"ping"}` 时服务端 MUST 返回 `{type:"pong", code:0}`。服务端 90 秒未收到任何客户端消息 MUST 判定半开连接并主动关闭。

#### Scenario: 心跳响应
- **WHEN** 客户端发送 `{type:"ping", v:1}`
- **THEN** 服务端返回 `{type:"pong", code:0, msg:"ok", data:null, v:1}`

#### Scenario: 空闲超时关闭
- **WHEN** 服务端 90 秒未收到任何客户端消息（含 ping）
- **THEN** 服务端主动关闭该连接

### Requirement: 运行时错误处理
`call_agent` 异常等运行时错误 SHALL 返回 `{type:"reply", code:<ErrorCode>, data:{msg_id}, v:1}`，连接 MUST 保持不关闭。

#### Scenario: agent 调用异常
- **WHEN** `call_agent` 抛出异常
- **THEN** 返回 `{type:"reply", code:<INTERNAL_ERROR>, data:{msg_id}, v:1}`，连接保持，客户端可继续发消息
