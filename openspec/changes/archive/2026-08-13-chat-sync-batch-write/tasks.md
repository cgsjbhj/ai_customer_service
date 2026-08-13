## 1. ChatFetcher.fetch_day 改为 async generator

- [x] 1.1 修改 `scheduler/chat_sync/fetcher.py` 中 `ChatFetcher.fetch_day`：返回类型改为 `AsyncGenerator[Tuple[Dict[date, List[Dict[str, Any]]], int], None]`，删除 `all_decrypted` 累积列表，将 while 循环内的解密结果改为逐批处理（`_ensure_known_rooms` + `_resolve_senders` + `_group_by_date`），有结果则 `yield (batch_result, seq)`
- [x] 1.2 保持 seq 前进逻辑不变（SDK 响应 seq > max(item.seq) > 保持不变），空批次（解密后无有效消息）不 yield，`has_more=False` 时 generator 自然结束
- [x] 1.3 更新 `ChatFetcher` 的 docstring 与 `fetch_day` 的类型注解，明确每批 yield 的语义
- [x] 1.4 补充/更新 `backend/tests/unit/test_chat_sync_fetcher.py`：覆盖单批 yield、多批 yield、空结果不 yield、sender/群元数据缓存跨批复用

## 2. daily_chat_sync 改为 async for 逐批消费

- [x] 2.1 修改 `scheduler/chat_sync/sync_task.py` 中 `daily_chat_sync`：将 `messages_by_date, latest_seq = await fetcher.fetch_day(...)` 改为 `async for batch_msgs, batch_seq in fetcher.fetch_day(...)`，循环内逐批调用 `_resolve_image_metas` 与 `persister.persist_by_date`
- [x] 2.2 累计统计所有批次的日期数与消息数，输出「本批完成」与「累计完成」日志
- [x] 2.3 确认 `sync_all_known_members` 仍在 `async for` 循环全部结束后执行（保持现有 try/except 包裹）

## 3. 去除目标日期过滤 + 死代码清理

- [x] 3.1 修改 `scheduler/chat_sync/fetcher.py`：`fetch_day` 删除 `collect_targets` 参数；`_group_by_date` 删除 `collect_targets` 参数及其 `not_in_target` 过滤分支（保留按 roomid/格式化/msgtime 归日逻辑）
- [x] 3.2 修改 `scheduler/chat_sync/sync_task.py`：删除 `target_dates` 查询与 `if not target_dates: return` 早退、`fetch_day()` 调用不传 `collect_targets`；删除 `_build_target_dates_async` 函数；清理 `timedelta` 等不再使用的 import
- [x] 3.3 删除 `app/repositories/chat_record.py` 中 `CollectionTrackerRepository.get_missing_dates` 与 `get_seq_before_date`（死代码）
- [x] 3.4 同步清理测试：删 `tests/unit/test_chat_record_repository.py` 的 2 个 get_missing_dates 测试；删 `tests/unit/test_sync_task_resolve.py` 的 `TestBuildTargetDatesAsync` 类并修正 import

## 4. 测试与验证

- [x] 4.1 运行后端全量单元测试 `cd backend && .venv/bin/python -m pytest`，772 passed（13 个既有失败与本次改动无关：security/yjy/roles/chat_analysis_report）
- [x] 4.2 跑后端测试覆盖率检查：覆盖率 77.48% 达标（阈值 70%）
- [x] 4.3 运行 `ruff format` 与 `ruff check`，6 个改动文件 All checks passed + 已格式化

