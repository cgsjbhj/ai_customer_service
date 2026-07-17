## Context

当前 `wecom_external_users` 表的数据由 `ChatFetcher._resolve_senders` 被动填充：仅在本批次消息中出现未命中 `wecom_external_users` 表的 `from_user` 时，才会按 `roomid` 调用 `get_group_detail` 整群补录。此机制存在两个不足：

- **不覆盖全群成员**：没有作为消息发送者的群成员不会被录入
- **不更新已有记录**：`bulk_upsert_from_group` 对已存在的 `wx_user_id` 跳过更新，企微侧成员改名/类型变更后，本地数据不会同步

另外，消息查看端点 `GET /chat-records/messages` 直接返回原始 `from_user`（企微 userid），前端无法直接得到用户真实名称。

## Goals / Non-Goals

**Goals:**
- 每日定时任务结束后，对所有已验证群（`_known_roomids`）全量拉取 `get_group_detail` 的 `member_list`，同步所有成员到 `wecom_external_users` 表
- 已存在记录的 `name`、`user_type`、`group_name` 同步更新（非跳过），确保数据与企微一致
- `GET /chat-records/messages` 端点返回的 `from_user` 从原始 userid 改为 `wecom_external_users.name`
- 保留原始 userid 通过新增的 `from_user_id` 字段暴露

**Non-Goals:**
- 不修改前端页面（仅后端 API 响应格式变更）
- 不修改数据库表结构（无 DDL 变更）
- 不新增外部依赖
- 不涉及权限改造

## Decisions

### Decision 1: 全量同步放在 `daily_chat_sync` 末尾，独立方法 `_sync_all_members`

- **方案**：采集 + 持久化完成后，对所有 `_known_roomids` 逐个调用 `get_group_detail`，将 `member_list` 写出到 `WecomExternalUserRepository.bulk_upsert_from_group`
- **为什么**：复用已有的 `WeworkAPI.get_group_detail` 和 `bulk_upsert_from_group` 方法，避免重复造轮子；放在末尾不影响采集任务的主流程
- **替代方案**：新增独立定时任务单独拉群成员。拒绝原因：增加调度复杂度，且已知群集合只在采集任务中有
- **限频**：复用 `_ensure_known_rooms` 中的 300ms 间隔逻辑，避免触达企微 API 频率限制

### Decision 2: `bulk_upsert_from_group` 增加 UPDATE 模式参数

- **方案**：为 `bulk_upsert_from_group` 新增 `update_existing: bool = False` 参数，调用方传 `True` 时对已存在记录同步更新 `name/user_type/group_name`
- **为什么**：保留现有仅 INSERT 的行为（`_resolve_senders` 中使用）不变，不同调用方控制不同策略
- **替代方案**：新建一个 `bulk_update_from_group` 方法。拒绝原因：与 `bulk_upsert_from_group` 逻辑高度重叠，增加维护成本
- **注意**：`group_id` 不由采集自动填充（由运营手动维护），即使 UPDATE 模式也不更新 `group_id`

### Decision 3: 采集存储时直接将 `from_user_name` 写入消息体

- **方案**：在 `_group_by_date` 写入消息体时，除了现有的 `from_user`（原始 userid）和 `from`（名称），再新增 `from_user_name` 字段存放解析后的用户真实名称
- **为什么**：这样 `GET /chat-records/messages` 端点直接读出预存字段即可，无需在查询时查表转换，无额外 DB 查询，且历史数据一次写好永久可用
- **替代方案**：运行时查表转换。拒绝原因：每条消息都需要一次性批量查 DB，且当 `wecom_external_users` 数据更新时历史消息的显示可能滞后，不如存储时即确定
- **注意**：`from_user` 保持原始 userid 不变（与现有 spec 一致），`from` 和 `from_user_name` 均为用户名称（取值相同），前者兼容前端现有用法，后者语义更明确

### Decision 4: 外部用户同步失败不中断采集主流程

- **方案**：全量同步步骤包裹在 try-except 中，失败仅记录日志，不影响采集任务的正常完成和 `last_seq` 更新
- **为什么**：成员同步是辅助增强功能，采集消息本身才是主流程

## Risks / Trade-offs

| 风险 | 缓解措施 |
|------|---------|
| 全量同步增加 API 调用次数（N 个群 × 1 次群详情） | 复用 300ms 间隔限频；已在 `_known_roomids` 中的群在采集过程中已经验证过（已验证群数通常 ≤ 200） |
| bulk_upsert 的 UPDATE 模式下可能误更新运营手动维护的 `user_type` | 运营手动维护的 `user_type` 本就应该与企微侧保持一致；如需锁定某条记录不自动更新，可考虑未来加 `is_locked` 字段（非本变更范围） |
| 消息体 `from_user_name` 在存储时确定，若后续 `wecom_external_users` 中用户改名，历史消息不随之更新 | 这是可接受的权衡：历史消息保留采集时刻的快照，视觉上更一致；若需全量回填可单独安排离线任务 |

## Open Questions

对于 Decision 2 中 `user_type` 的 UPDATE 策略：现有 spec 规定 new records 的 `user_type` 映射规则，但对于已存在的记录，运营可能手动修改过 `user_type`。UPDATE 模式下是否应该覆盖？目前方案是覆盖（与企微保持一致），未来可通过 `is_locked` 字段提供锁定能力。
