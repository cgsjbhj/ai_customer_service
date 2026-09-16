## Why

有机云 webhook 推送存在三类需要过滤/准入的内容，若不处理会污染客服 agent 或触发平台重推：其一，图片两段式的第一阶段占位消息（`type=chat.message` 且 `contentType=7`，`pic` 为空）当前被误当普通消息发布任务，产生「无意义图片消息」；其二，有机云还会推送 `robot.login` 等**非消息事件**（无 `conversationId`），当前在 `WebhookRequest` 构造时 pydantic 校验失败返回 500，非 2xx 诱发平台重推（2026-09-16 生产日志 6 例，时间线已现重推特征）；其三，**系统通知消息**（`type` 仍为 `chat.message`、`contentType=1011`，如「接单助理14加入了群聊」）事件类型白名单拦不住，被当普通消息发布任务，诱发机器人对进群/撤回等通知回话（2026-09-16 生产日志，gm-backend-api pod 日志 2017 行）。需在 webhook 入口做消息准入过滤。

## What Changes

- **事件类型白名单准入**：`_send_message_webhook` 在回声拒收之后、IP 解析之前按 `type` 白名单过滤（暂仅放行 `chat.message`），非白名单记 warning 并返回 200 空占位（礼貌拒绝，防重推）；置于 `resolve_session` 之前，杜绝为无会话事件创建 `webhook:session:None` 脏映射。`message.image` 暂不在白名单，图片链路停用（恢复时加回常量即可）。
- **消息形态白名单准入（contentType）**：紧随事件类型白名单之后按 `contentType` 白名单过滤（放行 `1`=普通文本、`7`=图片占位），拒收 `1011` 系统通知及未知形态（记 warning 返回 200 空占位）；用户决策（2026-09-16）只接普通消息，系统通知一律不要。
- **图片占位过滤**：`ImageMergeStage` 第一阶段判定从 `request.pic` 改为 `contentType == 7`，缓存后短路（不发布任务），仅第二阶段 `message.image` 发布合并任务。

## Capabilities

### New Capabilities
- `webhook-event-type-filter`: 事件类型白名单准入（非消息事件拒收 + 图片链路暂停用）+ 消息形态白名单准入（系统通知拒收）。

### Modified Capabilities
<!-- 图片第一阶段占位过滤是对现有 webhook-image-merge spec 的代码修复（spec 已规定 contentType=7 缓存且不发布任务，代码实现用 request.pic 判断偏离了 spec），无 spec 级行为变更，故不列 delta。 -->

## Impact

- 后端修改：`app/api/endpoints/conversations.py`（`_send_message_webhook` 增加事件类型白名单过滤 + 消息形态白名单过滤 + 模块级白名单常量）、`app/services/webhook_pipeline.py`（改 `ImageMergeStage` 第一阶段判定）
- 新增测试：事件类型准入、消息形态准入、图片合并
- 无新增外部依赖；无数据库变更。

<!-- 2026-09-16 用户决策：非客户过滤（senderId→user_type）+ test-chat 测试模式 + wecom_external_users 表结构变更整体移出本 change（已实现部分已回滚），如后续需要另开 change。 -->
