## Why

当前 `daily_chat_sync` 采集链路在 `fetch_day` 中把所有 SDK 批次的消息累积到内存 `all_decrypted`，全部拉取+解密+格式化完成后才一次性交给 `persist_by_date` 入库。当某日消息量大（数千条跨多群聊）时，内存峰值高；且若在拉取中途异常退出，已拉取但尚未入库的消息全部丢失，需重拉。改为每批 SDK 消息（约 500 条）拉取+解密+格式化后立即入库，可降低内存峰值并让已入库批次在中断时得以保留。

> 注：同日期同群聊「增量合并写入」与「进度增量累计」已由已归档 change `fix-chat-sync-cross-day-boundary` 实现（`upsert` 按 msgid 去重合并、`mark_collected` 累加净增量）。本 change 仅聚焦「分批入库」这一剩余需求。

## What Changes

- **`ChatFetcher.fetch_day` 改为 async generator**：每批 SDK 拉取+解密后立即做群验证 + 发送者解析 + 按日期分组，随即 `yield (batch_messages_by_date, current_seq)`，不再在内存中累积全部消息。
- **`daily_chat_sync` 改为 `async for` 逐批消费**：每批调用 `_resolve_image_metas`（下载图片+COS 上传）与 `persister.persist_by_date`（独立短 session 事务），逐批入库。
- **发送者/群元数据缓存跨批复用**：`ChatFetcher` 实例的 `_room_detail_cache`、`_room_name_map`、`_known_roomids` 保持跨批有效，不因逐批处理重复调群详情 API。
- **去除目标日期过滤**：SDK 增量拉取（基于 `last_seq`）本就只拉「上次游标之后」的全部新消息，再叠加「目标日期过滤」属于反模式——它正是跨日边界消息被 `not_in_target` 丢弃而 seq 已推进的 bug 根源。去除后，拉到的所有群聊消息按 `msgtime`（东八区）自然分天全部入库，跨日边界消息不再丢失，且每批拉取必有持久化（不再出现「拉了 500 条但被日期过滤丢弃、不入库」）。
- **清理死代码**：`_build_target_dates_async`、`CollectionTrackerRepository.get_missing_dates`、`CollectionTrackerRepository.get_seq_before_date` 在去除目标日期后无有效调用（`get_seq_before_date` 原本零调用者），连同对应测试一并删除。

> 注：同日期同群聊「增量合并写入」与「进度增量累计」已由已归档 change `fix-chat-sync-cross-day-boundary` 实现（`upsert` 按 msgid 去重合并、`mark_collected` 累加净增量）。`upsert` 返回净增量 delta 保证了即便同日多次入库（如当天凌晨段 + 次日补全白天段），计数也不会虚高。partial/success 状态机仍保留：任务每天 01:00 跑只能拉到当天凌晨段，当天恒 partial、次日补全翻转 success。

## Capabilities

### New Capabilities
<!-- 本 change 不引入新 capability，仅给既有 chat-record-sync 增加 requirement -->

### Modified Capabilities
- `chat-record-sync`: 采集链路从「全量拉取后一次性入库」改为「每批 SDK 消息（约 500 条）拉取+解密+格式化后立即分批入库」，每批独立 DB 事务；**去除目标日期过滤**，SDK 增量拉取到的所有群聊消息按 msgtime 自然分天全部入库。

## Impact

- 受影响代码：`scheduler/chat_sync/fetcher.py`（`fetch_day` 改为 async generator、`_group_by_date` 去除日期过滤）、`scheduler/chat_sync/sync_task.py`（`daily_chat_sync` 改为 `async for` 循环、删除 `_build_target_dates_async`）
- **死代码清理**：`app/repositories/chat_record.py` 删除 `get_missing_dates`、`get_seq_before_date`
- 受影响测试：`tests/unit/test_chat_record_repository.py`（删 get_missing_dates 测试）、`tests/unit/test_sync_task_resolve.py`（删 TestBuildTargetDatesAsync 类、改 import）
- 受影响规格：`openspec/specs/chat-record-sync/spec.md`（新增「分批入库」requirement；同步既有「采集目标日期包含启动当天」requirement 的失效边界）
- **无需改动**：`scheduler/chat_sync/persister.py`（persist_by_date 已支持独立事务 + 增量 mark_collected + partial/success 状态机）、`ChatRecordRepository.upsert`（msgid 去重合并已实现）
- 无 API 变更、无数据库迁移、无新依赖
