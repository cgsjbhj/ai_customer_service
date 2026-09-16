## Context

图片两段式（有机云真实行为）：第一阶段 `chat.message` + `contentType=7`（`pic` 空，占位）→ 第二阶段 `message.image` + `contentType=7`（`pic` 有值）。现有 `ImageMergeStage` 用 `request.pic` 判断第一阶段，导致 `pic` 空的占位被误发布任务——偏离 `webhook-image-merge` spec（spec 规定 `contentType=7` 缓存且不发布）。

非消息事件（2026-09-16 生产事故）：有机云推送 `robot.login` 等事件类通知，无 `conversationId`。入口 `SendMessageRequest.conversationId` 为 `Optional`（宽进），但内部 `WebhookRequest.conversationId: str` 必填——双层 schema 契约割裂导致 `conversations.py` 构造时抛 `ValidationError` → 500 → 平台重推（日志 04:58/05:03/05:05 波次已现重推特征）。且炸之前 `resolve_session(None)` 已执行，在 Redis 留下 `webhook:session:None → uuid` 脏映射（TTL 600s，所有无会话事件共享）。

系统通知消息（2026-09-16 生产日志）：有机云把「进群/撤回」等系统提示以 `type=chat.message` + `contentType=1011` 推送（普通文本为 `contentType=1`），事件类型白名单拦不住，占位日志实例「接单助理14加入了群聊」全链路放行被发布任务，诱发机器人对通知回话。

## Goals / Non-Goals

**Goals:**
- webhook 入口按事件类型准入，拒收非消息事件（robot.login 等），消除 500 与平台重推、杜绝脏映射。
- webhook 入口按消息形态（contentType）准入，拒收系统通知（1011）及未知形态，只放行普通消息。
- 修复图片第一阶段占位被误发布的问题（对齐 spec）。

**Non-Goals:**
- 不实现图文配对、多模态识别（属 Change 2-B / 2-C）。
- 不改变图片第二阶段孤立到达的行为（保持现有 spec「独立发布」）。
- 不放宽 `WebhookRequest.conversationId` 为 Optional——事件在白名单层已拒，进入消息链的 `chat.message` 必有会话；若未来出现 `type=chat.message` 且 `conversationId=None` 的推送，属有机云异常数据，记为已知边界不防御。
- 非客户过滤（senderId→user_type）、test-chat 测试模式、`wecom_external_users` 表结构变更整体移出本 change（2026-09-16 用户决策，已实现部分已回滚），如后续需要另开 change。

## Decisions

### 1. 图片占位过滤：`ImageMergeStage` 第一阶段判定改 `contentType == 7`

```python
if request.type == "message.image":    # 第二阶段
    ...                                 # 读缓存合并 → 发布
if request.contentType != 7:
    return StageResult.CONTINUE         # 非图片 → 原样放行
# 第一阶段 chat.message + contentType=7 → 无条件缓存占位, 短路不发布
await cache(request)
return StageResult.SHORT_CIRCUIT
```

- 备选：保持 `request.pic` 判断。否决——`pic` 空的第一阶段占位会漏判，继续被误发布。
- 第二阶段孤立到达（缓存过期）：保持现有 spec「独立发布」，不在此 change 改动。
- `ImageMergeStage` 由 extract-robot-mention-cleanup change 从 `handle_image_merge` 重构而来，原 `return None` 语义映射为 `StageResult.SHORT_CIRCUIT`。

### 2. 事件类型白名单准入：endpoint 层过滤，`resolve_session` 之前

```python
_WEBHOOK_ALLOWED_TYPES = frozenset({"chat.message"})   # conversations.py 模块级常量

# _send_message_webhook 内，回声拒收之后、IP 解析之前：
if req.type not in _WEBHOOK_ALLOWED_TYPES:
    logger.warning(
        f"webhook 事件类型拒收: type={req.type}, robotKey={req.robotKey}, "
        f"messageId={req.messageId}, conversationId={req.conversationId}"
    )
    return success(_empty_pair())
```

- **位置选 endpoint 而非 pipeline**：`WebhookPipeline` 各链节在 `resolve_session` **之后**运行，放 pipeline 挡不住 `webhook:session:None` 脏映射；与回声拒收（gm- 前缀）同层，构成「零成本礼貌拒绝」序列：回声拒收 → 事件类型拒收 → IP 解析 → robotKey 解析 → 会话映射 → 责任链。
- **200 空占位而非 4xx**：沿用既有认知——非 2xx 诱发平台重推风暴；对事件类推送的拒绝是「礼貌拒绝」。
- **白名单暂仅 `chat.message`**（用户决策 2026-09-16）：`message.image` 不放行 → 图片两段式第二阶段被拒，**图片链路整体停用**。第一阶段占位（`chat.message`+`contentType=7`）仍在白名单内，会被 `ImageMergeStage` 缓存并短路（无害，TTL 过期自动清理）——故第一阶段判定修复仍必要（防占位被误发布）。恢复图片功能 = 把 `"message.image"` 加回 `_WEBHOOK_ALLOWED_TYPES`，缓存机制原样可用。
- **warning 含 type/robotKey/messageId**：日志是观察有机云推送了哪些被拒类型的唯一窗口，未来发现需加白的新消息类型以此为据。
- 备选：黑名单枚举已知事件类型。否决——有机云事件类型不可枚举全（robot.login/robot.logout/…），漏一个就重演 500；白名单对未知类型默认拒，语义与责任链能力精确对齐。

### 3. 消息形态白名单准入：紧随事件类型白名单，同层同模式

```python
_WEBHOOK_ALLOWED_CONTENT_TYPES = frozenset({1, 7})   # 1=普通文本, 7=图片占位

# _send_message_webhook 内，事件类型白名单之后、IP 解析之前：
if (req.contentType or 1) not in _WEBHOOK_ALLOWED_CONTENT_TYPES:
    logger.warning(
        f"webhook 消息形态拒收: contentType={req.contentType}, robotKey={req.robotKey}, "
        f"messageId={req.messageId}, conversationId={req.conversationId}, "
        f"content={rejected_content[:50]}(len={len(rejected_content)})"
    )
    return success(_empty_pair())
```

- **根因**：系统通知与用户消息共用 `type=chat.message`（有机云推送契约），事件类型维度无法区分，必须下沉到 `contentType` 维度过滤。
- **白名单而非仅黑名单 1011**（用户决策 2026-09-16「只接普通消息」）：与事件类型白名单同哲学——有机云 contentType 枚举不可知全，黑名单漏一个系统形态就重演「机器人对通知回话」；默认拒 + warning 观察窗口。
- **7 必须放行**：图片第一阶段占位（`chat.message`+`contentType=7`）经入口放行后由 `ImageMergeStage` 缓存并短路；若在此拒掉 7，图片链路恢复（`message.image` 加回事件白名单）时第一阶段缓存机制失效。
- **contentType 缺省兜底 1**：对齐 `_send_message_webhook` 内 `WebhookRequest` 构造的 `contentType=req.contentType or 1` 默认，两处判定口径一致。
- **warning 含 contentType 与 content 片段**：系统通知内容多样（进群/撤回/改名…），content 片段是识别形态、决定是否扩白的观察依据。

## Risks / Trade-offs

- [白名单拒掉有机云未来新增的消息类型] → 拒收时 warning 落日志（含 type），可据日志快速加白；默认拒比默认放行安全（放行未知类型 = 未知格式数据进 agent）。
- [消息形态白名单拒掉未来新增的正常消息形态] → 拒收 warning 含 contentType 与 content 片段，可据日志快速加白；与事件类型维度同风险姿态。
- [图片链路停用期间 `message.image` 全被拒] → 预期内（用户决策），第一阶段占位缓存 TTL 自动过期，无残留副作用；恢复仅需加白名单常量。
