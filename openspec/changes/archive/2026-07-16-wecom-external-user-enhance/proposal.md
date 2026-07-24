## Why

当前 `wecom_external_users` 外部用户主数据存在两个关键缺失：

1. **用户来源缺失**：外部用户数据仅通过消息发送者补录（`_resolve_senders`）被动填充，不覆盖全群成员；已录入的用户信息（name/user_type）不会随群详情更新而刷新，导致数据陈旧。
2. **消息中缺少 `from_user_name`**：采集存储的消息体中只有原始 `from_user`（企微 userid）和 `from`（当前端用字段），没有独立的 `from_user_name` 字段。前端无法直接通过响应获取该条消息发送者的真实名称。

这两个问题导致外部用户数据不完整、不准确，且消息查看体验差。

## What Changes

1. **`daily_chat_sync` 定时任务全量同步已知群的全体成员**：在每日采集流程结束时，对所有已验证的群（`_known_roomids`）调用 `get_group_detail`，将群的全部成员写入 `wecom_external_users` 表。**已存在的记录更新 name/user_type/group_name**（不再跳过），确保外部用户数据与企微侧保持同步。
2. **采集存储时新增 `from_user_name` 字段**：在 `ChatFetcher._group_by_date` 对消息分组时，将已解析的用户名称同步写入消息体的 `from_user_name` 字段（与 `from_user` 原始 userid 平级存放）。`GET /chat-records/messages` 端点直接暴露该预存字段，不做运行时转换。

## Capabilities

### New Capabilities
- `external-user-sync`: 定时全量同步企微外部群成员到 `wecom_external_users` 表，含新增与更新逻辑
- `message-from-user-resolve`: 采集存储时在消息体中新增 `from_user_name` 字段存放用户真实名称

### Modified Capabilities
- （无需修改现有 spec，仅补充实现）

## Impact

- **后端 API**：`GET /chat-records/messages` 响应体 `ChatMessageItem` 新增 `from_user_name` 字段
- **定时任务**：`scheduler/chat_sync/sync_task.py` 新增全量成员同步步骤
- **数据写入**：`WecomExternalUserRepository.bulk_upsert_from_group` 需增加 UPDATE 逻辑（当前仅 INSERT 不更新）；`fetcher.py` `_group_by_date` 新增 `from_user_name` 写入
- **无数据库表结构变更**、**无前端页面变更**、**无新增外部依赖**
