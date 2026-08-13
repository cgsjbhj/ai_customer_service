## Context

`daily_chat_sync` 采集链路的现有结构（详见 `proposal.md - Why`）：

- `_build_target_dates_async` 只产出「前一天 + 缺失日期」，不含启动当天。
- `fetch_day` 从全局 `MAX(last_seq)` 拉取，游标 `seq` 只前进不回退；消息按 `msgtime` 归入日历日期，非目标日期消息被 `_group_by_date` 丢弃，但 `latest_seq` 已推进到它们之后。
- `ChatRecordRepository.upsert` 对已有 `(date, roomid)` 记录做全量覆盖（`existing.messages_json = messages`）。
- `mark_collected` 覆盖式写 `message_count`/`last_seq`，`status` 恒 `success`。
- `_group_by_date` 用 `date.fromtimestamp(msgtime / 1000)`（服务器本地时区）归日。

本 change 聚焦跨日边界丢消息，**不涉及** `fetch_day` 改 async generator 的分批写入（另行处理）。

## Goals / Non-Goals

**Goals:**
- 跨日边界（启动当天凌晨）消息被采集落库，不再因 `not_in_target` 丢弃。
- 引入 `partial`/`success` 状态机，当天部分采集可被次日补全、任务失败可被补拉兜底。
- 同日期同群聊多次采集时正确合并，不覆盖、不丢计数。
- `msgtime` 归日固定东八区，与服务器时区解耦。

**Non-Goals:**
- 不改 `fetch_day` 的批量拉取方式（不引入 async generator / 每 500 条分批写入）。
- 不改 `chat_record_days` / `collection_tracker` 表结构（无 alembic 迁移）。
- 不改读取端 API（`GET /chat-records/messages`、群日报等）。
- 不回填/修正历史已落库消息的 `collect_date`。

## Decisions

### D1: 目标日期加启动当天，而非拉取时截断游标

**选择**: `_build_target_dates_async` 把 `today` 加入目标日期，靠 `_group_by_date` 保留它，游标照常推进到 `latest_seq`。

**替代方案**: 在 `fetch_day` 拉取循环里检测 `msg_date` 越过目标日期即停，并把游标精确停在「目标日期最后一条」的 seq。不选的原因：`GetChatData(seq, limit=500)` 批量返回，无法原子停在批内某条，seq 边界有 off-by-one 风险（`GetChatData` 语义是「返回 seq 之后」，停在目标日期末尾需在批内截断），且无法覆盖「缺失日期」非连续回填场景。加 today 后，`latest_seq` 推进到今天凌晨是**正确**的——因为今天凌晨消息已被保留入库，游标越过它们没有丢数据。

### D2: 引入 partial/success 状态机，get_missing_dates 联动

**选择**: `CollectionTracker.status` 支持 `partial` 与 `success` 两个取值（字段本身 String 不变，仅新增常量 + 语义）。启动当天 `mark_collected` 用 `partial`；前一天与缺失日期用 `success`。`get_missing_dates` 改为「补拉窗口内 `status != success` 的日期视为缺失」。

**关键点**: `partial` 必须与 `get_missing_dates` 联动才有兜底价值——否则当天采成 partial 后，若次日任务失败，该记录会一直卡在 partial 无人补拉。当前 `get_missing_dates` 只看「有无 tracker 记录」不看 status，需加 `status == success` 过滤。

**补拉边界（已知限制）**: `get_missing_dates` 把缺失/partial 日期纳入 target_dates，但企微 SDK 游标 `seq` 只进不退（`sync_task.py` 注释已承认），回填起点始终用全局 `MAX(last_seq)`（`get_last_seq`），**不**用 `get_seq_before_date`（该方法当前无调用方）。因此补拉仅对「缺失日期的消息 seq 高于当前 last_seq」有效——即「昨天 partial」可被次日补全（其剩余消息高于 last_seq）；但**早于昨天的缺失日期**消息全部低于 last_seq，永远拉不到，会形成每日空转（重复加入 targets 却拉不到）。根因是 SDK 游标限制，非本 change 引入，接受。

**替代方案**: 只加状态字段、不动 `get_missing_dates`。不选：partial 状态失去兜底作用，等于没做。

### D3: upsert 应用层合并（msgid 去重）+ 返回净增量

**选择**: 对已有记录，读取 `existing.messages_json`，与新消息按 `msgid` 去重合并（`{msgid: msg}` dict，后到覆盖先到），再按 `msgtime` 升序排序，`message_count = len(merged)`。`upsert` 返回 `Tuple[ChatRecordDay, int]`，第二个值为**本次净增消息数**（合并后总数 - 合并前总数，新建时 = 批大小），供 `mark_collected` 累加，避免传入原始批大小在 msgid 重叠时导致 `message_count` 虚高。

**替代方案**: SQL 层 `jsonb_insert`/`jsonb_concat`。不选：数组展开→去重→聚合逻辑复杂，可读性差，且单日单群消息量（数百条）应用层合并开销可忽略。

### D4: mark_collected 增量累计（净增量）

**选择**: `mark_collected` 对已存在记录做 `message_count += delta`（delta = upsert 返回的净增量）、`last_seq = max(existing, new)`；新建记录保持原有赋值。

**原因**: 同一天（启动当天）会被采多次（凌晨段 + 次日白天段），覆盖式写会丢掉前一次的计数与 seq。累加语义是「同一天多次采集」的必要条件；且必须累加**净增量**而非原始批大小——否则 msgid 重叠（SDK 批内重复、seq 回退重拉等场景）时计数虚高。

### D5: status 传递方式

**选择**: `persist_by_date` 增加 `today` 参数（默认 `today_cst()`），内部判定 `status = "partial" if collect_date == today else "success"`，传给 `mark_collected`。

**替代方案**: 在 `daily_chat_sync` 里按日期分两次调 persist。不选：persist_by_date 内聚更清晰，且 `today` 可注入便于测试。

### D6: msgtime 固定东八区归日 + today 统一时区基准

**选择**: `_group_by_date` 改用 `datetime.fromtimestamp(msgtime / 1000, tz=CST).date()`；同时 `today` 取值从 `date.today()`（依赖服务器时区）改为 `today_cst()`（固定东八区），两者时区基准一致。

**原因**: `date.fromtimestamp` 与 `date.today()` 都依赖服务器本地时区，容器跑 UTC 时东八区凌晨消息会偏移 8 小时（归日错位），且 `today` 与 `collect_date` 时区不一致会导致 partial/success 判定错位（WARNING 1）。`CST`/`today_cst` 抽到公共 `utils/time_utils.py`，本 change 涉及的 fetcher/sync_task/persister 统一引用。（全项目散落的 14 处 `timezone(timedelta(hours=8))` 治理另开 change，本 change 仅统一本 change 涉及文件。）

## Risks / Trade-offs

- **[partial 状态被读取端误读]** `list_completed_by_date` 等查询以 `status == "success"` 过滤「已完成」日期，partial 日期不会被纳入，符合语义（未完成不导出）。→ Mitigation: 确认无其他读取端依赖「status 恒 success」假设；本次不改读取端。
- **[合并排序稳定性]** 同一毫秒多条消息（`msgtime` 相同）合并排序顺序不稳定。→ Mitigation: 排序键以 `msgtime` 为主，必要时以 `msgid` 为次级键；当前消息体保留原始数组顺序，影响可忽略。
- **[partial 与 chat-sync-batch-write 语义重叠]** 已存在的 `chat-sync-batch-write` change 定义了 upsert 合并与 `mark_collected` 增量更新，其 spec 声明 `status 始终 success`。本 change 的 `partial` 语义与之冲突。→ Mitigation: 本 change 独立推进跨日边界修复；`chat-sync-batch-write` 的分批写入部分后续单独处理，届时需在其归档时协调 `status` 语义（以本 change 的 partial 状态机为准）。
- **[时区改动不回填历史]** 已落库消息的 `collect_date` 不变，历史错位数据不自动修正。→ Mitigation: 接受；仅影响新采集。

## Migration Plan

1. 无需数据库迁移：`collection_tracker.status` 为 `String(32)`，直接支持 `"partial"` 取值。
2. 无需配置变更。
3. 部署后首次运行：启动当天被标 `partial`，次日作为「前一天」重采后翻转 `success`；历史数据不受影响。
4. 回滚：恢复旧代码即可，`status` 语义回退为恒 `success`；已落库的合并数据对读取端透明（读取端不感知写入是合并还是覆盖）。
