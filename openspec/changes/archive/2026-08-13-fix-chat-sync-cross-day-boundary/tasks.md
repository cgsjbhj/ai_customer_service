## 1. 数据层：repository + model

- [x] 1.1 在 `app/models/collection_tracker.py` 增加 `STATUS_SUCCESS = "success"` 与 `STATUS_PARTIAL = "partial"` 常量，并补充 `status` 字段注释说明两种取值语义
- [x] 1.2 修改 `app/repositories/chat_record.py` 的 `ChatRecordRepository.upsert`：对已有 `(collect_date, roomid)` 记录，读取 `existing.messages_json`，将新消息按 `msgid` 去重合并（后到覆盖先到）、按 `msgtime` 升序排序，更新 `message_count` 为合并后数量；新建记录路径保持不变。抽出私有 `_merge_messages` 辅助方法
- [x] 1.3 修改 `app/repositories/chat_record.py` 的 `CollectionTrackerRepository.mark_collected`：新增 `status: str = STATUS_SUCCESS` 参数；对已存在记录 `message_count += count`（累加）、`last_seq = max(existing, last_seq)`，`status` 更新为入参；新建记录按入参赋 status
- [x] 1.4 修改 `app/repositories/chat_record.py` 的 `CollectionTrackerRepository.get_missing_dates`：查询加 `CollectionTracker.status == STATUS_SUCCESS` 过滤，使 `partial`（及任何非 success）日期被视为缺失
- [x] 1.5 在 `backend/tests/unit/test_chat_record_repository.py` 补充单测：upsert 合并（已有+全部新 msgid、已有+部分重复 msgid、新建记录、空消息列表）；mark_collected 的 status 入参、message_count 累加、last_seq 取 max；get_missing_dates 视 partial 为缺失

## 2. 调度层：sync_task + persister

- [x] 2.1 修改 `scheduler/chat_sync/sync_task.py` 的 `_build_target_dates_async`：把启动当天 `today` 加入目标日期（与「前一天」「缺失日期」一起去重、降序排序）
- [x] 2.2 修改 `scheduler/chat_sync/persister.py` 的 `persist_by_date`：新增 `today: Optional[date] = None` 参数（默认 `date.today()`），调用 `mark_collected` 时 `status = partial if collect_date == today else success`
- [x] 2.3 修改 `scheduler/chat_sync/sync_task.py` 的 `daily_chat_sync`：将 `today` 传给 `persister.persist_by_date(...)`
- [x] 2.4 在 `backend/tests/unit/test_sync_task_resolve.py` 补充单测：`_build_target_dates_async` 返回列表含当天、前一天、缺失日期且去重；`persist_by_date` 对当天传 partial、对非当天传 success

## 3. 时区：fetcher

- [x] 3.1 修改 `scheduler/chat_sync/fetcher.py` 的 `_group_by_date`：将 `date.fromtimestamp(msgtime / 1000)` 改为 `datetime.fromtimestamp(msgtime / 1000, tz=timezone(timedelta(hours=8))).date()`，固定东八区归日
- [x] 3.2 在 `backend/tests/unit/test_chat_sync_fetcher.py` 补充单测：UTC 环境下东八区凌晨消息归入正确 `collect_date`

## 4. 验证

- [x] 4.1 运行后端全量测试 `cd backend && .venv/bin/python -m pytest`，确保现有测试全部通过
- [x] 4.2 运行覆盖率检查 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70`
