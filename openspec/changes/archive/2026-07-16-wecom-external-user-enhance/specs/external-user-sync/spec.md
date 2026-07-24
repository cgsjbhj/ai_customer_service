# external-user-sync Specification

## Purpose
在每日群聊采集任务结束后，全量同步已知群的所有外部群成员到 `wecom_external_users` 表，确保外部用户数据的完整性与时效性。

## ADDED Requirements

### Requirement: daily_chat_sync 结束时全量同步已知群成员

系统 SHALL 在 `daily_chat_sync` 任务的消息采集 + 持久化步骤完成后，对所有已验证群（`_known_roomids`）迭代调用 `WeworkAPI.get_group_detail(roomid, need_name=1)`，将每个群的 `member_list` 全量写入 `wecom_external_users` 表。

写入逻辑 MUST：
- **新成员 INSERT**：`wx_user_id` 不存在于表中时，按现有映射规则插入新记录
- **已存在成员 UPDATE**：`wx_user_id` 已存在于表中时，更新 `name`、`user_type`、`group_name` 字段（`group_id` 不更新，由运营手动维护）
- **同 roomid 在本批次内只拉一次群详情**（`_room_detail_cache` 复用）
- **限频**：每个 `get_group_detail` 请求间隔 ≥ 300ms

异常处理 MUST：
- 单个群的同步失败不中断采集主流程（try-except + 日志记录）
- 如果任务完全未配置 `corp_secret`（`WeworkAPI` 不可用），跳过全量同步步骤，日志记录

#### Scenario: 全量同步插入新成员

- **WHEN** 采集完成持久化后，某 roomid 的 `get_group_detail` 返回 30 个成员，其中 5 个不在 `wecom_external_users` 表中
- **THEN** 5 个新成员 INSERT 入表，已有 25 个成员 UPDATE name/user_type/group_name

#### Scenario: 全量同步更新已有成员

- **WHEN** 某成员在企微侧改名为"张三"，表中记录 `name="张四"`
- **THEN** 全量同步后表中该记录的 `name` 更新为"张三"

#### Scenario: 全量同步不更新 group_id

- **WHEN** 某成员在表中 `group_id=100`（运营手动设置），全量同步时 member_list 中该成员存在
- **THEN** `group_id` 字段保持 100 不变

#### Scenario: 同步失败不中断采集

- **WHEN** `get_group_detail` 对某个 roomid 抛出异常
- **THEN** 日志记录错误，跳过该 roomid 的同步
- **AND** 采集主流程正常完成，`last_seq` 正常更新

#### Scenario: API 未配置时跳过同步

- **WHEN** `WeworkAPI.is_configured` 返回 False
- **THEN** 全量同步步骤不执行，日志记录"企微 API 未配置，跳过成员同步"

#### Scenario: 同步时复用已缓存的群详情

- **WHEN** 全量同步时某 roomid 已经在 `_room_detail_cache` 中（采集阶段已获取过群详情）
- **THEN** 直接从缓存读取 `group_detail`，不重复调用 `get_group_detail` API

### Requirement: bulk_upsert_from_group 支持更新已有记录

`WecomExternalUserRepository.bulk_upsert_from_group` SHALL 新增 `update_existing: bool = False` 参数。当 `update_existing=True` 时：
- 对已存在记录的 `name`、`user_type`、`group_name` 更新为新值
- `group_id` 不被更新（保持现有值，由运营手动维护）
- `update_existing=False` 时行为不变（仅 INSERT，已存在记录跳过）

#### Scenario: update_existing=True 时更新已有记录

- **WHEN** 调用 `bulk_upsert_from_group(roomid, group_name, members, target_userid, update_existing=True)`，某成员已存在于表中
- **THEN** 该记录的 `name`、`user_type`、`group_name` 更新为 member_list 中的最新值
- **AND** `group_id` 保持表中原值

#### Scenario: update_existing=False 时行为不变

- **WHEN** 调用 `bulk_upsert_from_group(roomid, group_name, members, target_userid)`（默认 update_existing=False）
- **THEN** 行为与现有逻辑一致：已存在记录跳过不更新，仅 INSERT 新成员
