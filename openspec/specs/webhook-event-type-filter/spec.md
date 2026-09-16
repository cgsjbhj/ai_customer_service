# webhook-event-type-filter Specification

## Purpose

定义 webhook 入口对事件类型（`type` 字段）与消息形态（`contentType` 字段）的白名单准入规则：仅消息类推送（`chat.message`）且仅普通消息形态（`contentType` 1=文本 / 7=图片占位）进入处理链；非消息事件（如 `robot.login`）与系统通知（`contentType=1011`）礼貌拒收，杜绝 500、平台重推、脏会话映射与机器人对系统通知回话。

## Requirements

### Requirement: 事件类型白名单准入

系统 SHALL 在 webhook 入口（回声拒收之后、会话映射之前）按事件类型白名单准入：`type` 为 `chat.message` 的推送正常进入处理链；其余 `type` 的推送 SHALL 记 warning（含 `type`、`robotKey`、`messageId`）并返回成功空占位响应，不创建会话映射、不发布任务。

#### Scenario: 非消息事件拒收

- **WHEN** webhook 推送 `type=robot.login`（无 `conversationId`）
- **THEN** 记 warning 并返回成功空占位响应；不创建 `webhook:session:None` 脏映射，不发布任务

#### Scenario: 白名单内消息正常处理

- **WHEN** webhook 推送 `type=chat.message`
- **THEN** 正常进入后续处理链（IP 解析 → robotKey 解析 → 会话映射 → 责任链）

#### Scenario: 图片第二阶段事件暂停用

- **WHEN** webhook 推送 `type=message.image`
- **THEN** 记 warning 并返回成功空占位响应（图片链路停用为预期行为；恢复时将 `message.image` 加入白名单）

#### Scenario: 拒收日志可观察

- **WHEN** 任一非白名单类型推送被拒收
- **THEN** warning 日志 SHALL 包含 `type`、`robotKey`、`messageId` 字段，作为后续扩白名单的依据

### Requirement: 消息形态白名单准入

系统 SHALL 在 webhook 入口（事件类型白名单之后、会话映射之前）按消息形态白名单准入：`contentType` 为 `1`（普通文本）或 `7`（图片占位）的推送正常进入处理链；`contentType` 缺省时 SHALL 按 `1` 处理；其余 `contentType`（含 `1011` 系统通知）的推送 SHALL 记 warning（含 `contentType`、`robotKey`、`messageId`、`content` 片段）并返回成功空占位响应，不创建会话映射、不发布任务。

#### Scenario: 系统通知拒收

- **WHEN** webhook 推送 `type=chat.message` 且 `contentType=1011`（如「xx加入了群聊」进群提示）
- **THEN** 记 warning 并返回成功空占位响应；不创建会话映射、不发布任务（机器人不对该通知回话）

#### Scenario: 普通文本消息放行

- **WHEN** webhook 推送 `type=chat.message` 且 `contentType=1`
- **THEN** 正常进入后续处理链

#### Scenario: 图片占位放行

- **WHEN** webhook 推送 `type=chat.message` 且 `contentType=7`（图片第一阶段占位）
- **THEN** 入口放行进入责任链，由 `ImageMergeStage` 缓存并短路（图片链路恢复依赖此放行）

#### Scenario: 缺省 contentType 兜底

- **WHEN** webhook 推送 `type=chat.message` 且未携带 `contentType`
- **THEN** 按 `contentType=1`（普通文本）处理，正常进入处理链

#### Scenario: 未知消息形态拒收

- **WHEN** webhook 推送 `type=chat.message` 且 `contentType` 不在白名单且非 `1011`（未知形态）
- **THEN** 记 warning 并返回成功空占位响应（默认拒，warning 为扩白观察窗口）
