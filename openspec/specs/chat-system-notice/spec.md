# chat-system-notice Specification

## Purpose
对话区单向客服通知（欢迎语等）的渲染与生命周期管理。以独立 `SystemNotice` 类型承载，与问答 `MessagePair` 解耦；欢迎语作为消息流首条以客服气泡（`msg-bubble--ai`，不含头像）展示，新建场景置入、续聊场景抑制、多次触发覆盖，且不持久化为问答历史。

## Requirements
### Requirement: 欢迎语客服气泡展示
系统 SHALL 将 WebSocket 鉴权返回的欢迎语以**客服气泡**形式渲染在对话区，气泡样式 SHALL 复用现有 AI 回复气泡样式（`msg-bubble--ai`）、**不含头像**（与现有 AI 回复气泡视觉一致），SHALL NOT 使用全局 toast 通知（`message.info`）展示欢迎语。

#### Scenario: 新建会话以客服气泡展示欢迎语
- **WHEN** 用户新建会话（消息列表为空）且 WebSocket 鉴权成功收到 `welcome`
- **THEN** 对话区以客服气泡形式展示欢迎语内容（复用 `msg-bubble--ai` 样式、不含头像），不弹出全局 toast

#### Scenario: 不再调用全局 toast
- **WHEN** 收到鉴权帧 `data.welcome`
- **THEN** 不再调用 `message.info(welcome)`，欢迎语进入对话区 notices 状态

### Requirement: 续聊会话抑制欢迎语与多次触发覆盖
系统 SHALL 仅在当前会话消息列表为空（新建场景）时展示欢迎语；续聊历史会话（消息列表已加载非空）时 SHALL 丢弃 `welcome`，不重复展示。`onWelcome` 在同一会话内多次触发（如 WS 重连）时，`notices` SHALL 采用**覆盖**语义（重置为单条最新 welcome），SHALL NOT 累加堆叠。

#### Scenario: 续聊历史会话不重复弹欢迎语
- **WHEN** 用户续聊历史会话（`messages` 非空）且 WebSocket 鉴权再次推送 `welcome`
- **THEN** 欢迎语被抑制（不入 notices），对话区不展示欢迎语

#### Scenario: onWelcome 多次触发采用覆盖语义
- **WHEN** WS 重连等原因导致 `onWelcome` 在同一会话内多次触发
- **THEN** `notices` 重置为单条最新 welcome（覆盖），不累加堆叠多条欢迎语

### Requirement: SystemNotice 类型与 MessagePair 解耦
系统 SHALL 以独立 `SystemNotice` 类型（字段：`kind`、`content`、`at`）承载欢迎语等单向客服通知，与问答 `MessagePair` 类型解耦。欢迎语 SHALL NOT 通过修改 `MessagePair` 契约（如置空 `question`）来表达。`kind` 字段 SHALL 预留 `welcome` 与 `system` 取值以支持未来扩展（如转接通知、系统公告）。

#### Scenario: SystemNotice 不污染 MessagePair 契约
- **WHEN** 欢迎语被展示
- **THEN** 其数据存于独立 notices 状态，不进入 `messages` 问答列表，`MessagePair` 字段契约保持不变

#### Scenario: kind 字段预留扩展
- **WHEN** 未来新增"转接通知"或"系统公告"类单向消息
- **THEN** 复用 `SystemNotice` 类型，通过 `kind` 区分，无需新增独立数据结构

### Requirement: SystemNotice 作为消息流首条渲染
系统 SHALL 将 `SystemNotice` 作为消息流的**第一条**渲染于消息列表（`msg-list`）内、问答消息（`messages`）之前，**随消息正常滚动**（向下滚会滚走、回顶可见，非视口固定始终占屏）。气泡样式 SHALL 复用现有 AI 回复气泡样式（`msg-bubble--ai`），不含头像。SystemNotice SHALL NOT 与未认证欢迎屏（`.welcome` 区块）混淆——后者是连接前的占位屏，前者是连接后的客服气泡。

#### Scenario: 欢迎语作为消息流首条随滚动
- **WHEN** 对话区同时存在欢迎语 notice 与多条问答消息
- **THEN** 欢迎语 notice 渲染在问答消息之前（消息流顶部），随消息列表一起滚动，不以视口固定方式始终占屏

#### Scenario: 复用 AI 气泡样式且不含头像
- **WHEN** 渲染欢迎语 notice
- **THEN** 气泡复用 `msg-bubble--ai` 样式，与现有 AI 回复气泡视觉一致，不渲染头像

#### Scenario: 欢迎语不持久化为问答历史
- **WHEN** 用户刷新页面或重新进入同一会话
- **THEN** 欢迎语 notice 不写入后端 `messages_json` 持久化（纯前端内存态），续聊场景按"续聊抑制"规则不再展示
