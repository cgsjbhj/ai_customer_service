## 1. Repository 层改造

- [x] 1.1 修改 `WecomExternalUserRepository.bulk_upsert_from_group`：新增 `update_existing: bool = False` 参数；当 `update_existing=True` 时，对已存在记录更新 `name`、`user_type`、`group_name`（不更新 `group_id`）

## 2. 采集任务 `daily_chat_sync` 全量同步

- [x] 2.1 在 `ChatFetcher` 中新增 `async def sync_all_known_members(self) -> None` 方法：
  - 遍历 `_known_roomids`，对每个 roomid 从 `_room_detail_cache` 或调用 `get_group_detail` 获取群详情
  - 调用 `_user_repo.bulk_upsert_from_group(roomid, group_name, members, target_userid, update_existing=True)`
  - 每个 roomid 间隔 300ms，异常捕获记录日志
- [x] 2.2 在 `daily_chat_sync` 中，持久化步骤完成后（`persister.persist_by_date` 之后）调用 `fetcher.sync_all_known_members()`
- [x] 2.3 调用时检查 `WeworkAPI.is_configured`，未配置时跳过全量同步并记录日志

## 3. 采集存储时写入 from_user_name

- [x] 3.1 在 `ChatFetcher._group_by_date` 中，设置 `formatted["from"]` 后，同步写入 `formatted["from_user_name"]`（值与 `from` 相同）
- [x] 修复：`_resolve_senders` 中当调用了 `get_group_detail` 时，用 API 返回的 `member_list` 最新名称覆盖 `result_map`，确保 `from_user_name` 来自企微侧最新数据而非可能过期的 DB 记录

## 4. ChatMessageItem 新增 from_user_name 字段

- [x] 4.1 在 `ChatMessageItem` schema 中新增 `from_user_name: Optional[str] = None` 字段
- [x] 4.2 在 `list_messages` 端点中，构造 `ChatMessageItem` 时读取消息体的 `from_user_name` 传入

## 5. 测试

- [x] 5.1 为 `bulk_upsert_from_group(update_existing=True)` 编写单元测试（`test_wecom_user_repository.py`）：
  - 测试新成员 INSERT
  - 测试已有成员 UPDATE name/user_type/group_name
  - 测试 group_id 不被更新
  - 测试 update_existing=False 时行为不变
- [x] 5.2 为 `_group_by_date` 的 `from_user_name` 写入逻辑编写单元测试（`test_chat_sync_fetcher.py`）
- [x] 5.3 为 `list_messages` 的 `from_user_name` 响应字段编写集成测试（`test_chat_record_api.py`）

## 6. 代码规范检查

- [x] 6.1 运行 `ruff format .`
- [x] 6.2 运行 `ruff check . --fix`
- [x] 6.3 运行 `pytest --cov=app --cov-fail-under=40`
