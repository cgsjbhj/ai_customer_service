## Why

`daily_chat_sync` 每天 01:00 采集"昨天"的群聊消息，拉取游标是全局单调递增的 `seq`（消息入库序号），而消息按 `msgtime`（发送时间戳）归入日历日期，二者并非严格对齐。任务拉取"昨天"时，`seq` 游标会自然越过午夜边界、拉到"今天凌晨"的消息，但这些消息因不属于目标日期被 `_group_by_date` 丢弃，而游标 `last_seq` 已推进到它们之后——导致"今天凌晨"的消息在次日任务中被永久跳过、丢失。此外 `msgtime` 转日期用服务器本地时区，容器若为 UTC 会进一步放大日期错位。

## What Changes

- **目标日期加入启动当天**：`_build_target_dates_async` 把"今天"纳入目标日期，跨日边界（今天凌晨）消息不再被 `not_in_target` 丢弃。
- **引入 `partial` 采集状态**：`CollectionTracker.status` 支持 `partial`（当天仅采到部分）与 `success`（完整采完）。当天采集标记为 `partial`，次日作为"昨天"重采并翻转为 `success`；`get_missing_dates` 将 `partial` 视为缺失，作为任务失败时的补拉兜底。
- **`upsert` 增量合并**：`ChatRecordRepository.upsert` 对已有 `(collect_date, roomid)` 记录按 `msgid` 去重合并，而非全量覆盖，保证同一天多次采集（凌晨段 + 白天段）正确累加。
- **`mark_collected` 增量累计**：`message_count` 累加、`last_seq` 取 max，支持同一天多次采集时不丢失计数。
- **时区硬编码东八区**：`msgtime` 转日期显式使用 UTC+8，避免容器 UTC 时区导致日期偏移。

## Capabilities

### New Capabilities
<!-- 本 change 不引入新 capability，仅修改既有 chat-record-sync 的行为 -->

### Modified Capabilities
- `chat-record-sync`: 采集目标日期扩展至启动当天；`CollectionTracker` 引入 `partial`/`success` 状态机；`upsert` 改为按 `msgid` 去重合并；`msgtime` 转日期固定东八区。

## Impact

- 受影响代码：`scheduler/chat_sync/sync_task.py`（目标日期加今天、传 today 给 persister）、`scheduler/chat_sync/persister.py`（`mark_collected` 传 status）、`scheduler/chat_sync/fetcher.py`（`_group_by_date` 时区）、`app/repositories/chat_record.py`（`upsert` 合并、`mark_collected` 加 status + 增量累计、`get_missing_dates` 视 partial 为缺失）、`app/models/collection_tracker.py`（status 常量）
- 受影响规格：`openspec/specs/chat-record-sync/spec.md`
- 数据库：`collection_tracker.status` 新增 `"partial"` 取值（字段类型 String 不变）；`chat_record_days.messages_json` 写入语义从"全量覆盖"变为"按 msgid 去重合并"
- 无 API 变更、无新依赖
