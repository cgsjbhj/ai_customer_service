## Context

当前 `daily_chat_sync` 采集链路结构（`fetch_day` 全量累积 → 一次性入库）：

```
daily_chat_sync()
  ├── fetcher.fetch_day(seq, targets)       # 循环拉取全部 SDK 批次
  │     └── while has_more: _fetch_raw → decrypt → all_decrypted.append（累积全部）
  │     └── 循环结束后: _ensure_known_rooms → _resolve_senders → _group_by_date
  │     └── return (全部 messages_by_date, seq)
  ├── _resolve_image_metas(sdk, 全部 messages)  # 事务外下载图片+上传 COS
  └── persister.persist_by_date(全部 messages)  # 一个事务全量写入
```

已实现的（cross-day-boundary 归档）：
- `upsert` 按 msgid 去重合并（`_merge_messages`），返回 `(record, 净增量)`
- `mark_collected` 增量累计（count 累加净增量、last_seq 取 max、partial/success 状态机）
- `persist_by_date` 已支持独立短 session 事务 + `today` 参数判定 partial/success

`ChatFetcher._batch_size = 500` 是 SDK 每批拉取上限。

## Goals / Non-Goals

**Goals:**
- 每批 SDK 消息（~500 条）解密+格式化后立即持久化，不积压在内存
- 每批独立 DB 事务，已提交批次在中断时保留
- 保持 sender/群元数据缓存跨批复用，不重复调群详情 API

**Non-Goals:**
- 不改变 SDK 拉取逻辑（`_fetch_raw`、`get_chat_data` 不变）
- 不改变消息解密、格式化、sender 解析的数据处理逻辑
- 不改变 `upsert` 合并与 `mark_collected` 增量累计（已实现）
- 不改变 `persist_by_date` 的签名与事务边界（已支持逐批调用）
- 不改变前端读取 API 与 `chat_record_days` 表结构

## Decisions

### D1: `fetch_day` 改为 async generator，每批 yield

**选择**: 返回类型从 `Tuple[Dict[date, List[Dict]], int]` 改为 `AsyncGenerator[Tuple[Dict[date, List[Dict]], int], None]`。while 循环内每批解密后立即做 `_ensure_known_rooms` + `_resolve_senders` + `_group_by_date`，有结果则 `yield (batch_result, seq)`。

**替代方案**:
- 回调模式（`persist_callback` 参数）：耦合紧、测试不便，弃用。
- 显式返回批次迭代器：过度设计，弃用。

**关键点**: 每批的 `yield` 值就是原本「循环结束后」才会 `_group_by_date` 的结果，只是粒度从「全量」变为「单批」。`_room_detail_cache`、`_room_name_map`、`_known_roomids` 是实例属性，天然跨批复用。

### D2: 调用方 `daily_chat_sync` 用 `async for` 逐批消费

**选择**:
```python
async for batch_msgs, batch_seq in fetcher.fetch_day(last_seq, target_dates):
    image_metas = await _resolve_image_metas(session_factory, sdk, batch_msgs)
    await persister.persist_by_date(batch_msgs, batch_seq, image_metas, today)
```

**原因**: `_resolve_image_metas` 和 `persist_by_date` 都已经是「接收一批 messages_by_date」的签名，逐批传入即可，无需改签名。`persist_by_date` 每次调用开独立短 session 事务，天然满足「每批独立事务」。

### D3: 发送者解析逐批执行，缓存跨批复用

**选择**: 每批 yield 前调用 `_resolve_senders(batch_decrypted)`。`_resolve_senders` 内部先查表（`batch_get_by_wx_user_ids`），未命中的才调 `get_group_detail` 补录（有 `_room_detail_cache` 缓存）。

**权衡**: 逐批调用比全量一次性调用多几次短 session 的「查表」开销（同一 sender 跨批出现时重复查表）。但单批 500 条消息的 sender 重复率低，且都是短 session，开销可忽略。换来的是「每批独立事务 + 断点保留」，收益远大于开销。

### D4: 图片处理逐批执行，跨批去重依赖 DB 预检时序

**选择**: `_resolve_image_metas` 对每批独立调用。每批内部先做 DB 预检（`find_existing_by_md5s`）跨批去重，再逐条 `resolve_image_meta` 批内去重。

**正确性论证**: `async for` 循环顺序执行，第 N 批的 `_resolve_image_metas` 开始时，第 N-1 批的 `persist_by_date` 已 commit。因此第 N 批的 DB 预检能看到前批新建的 `file_record`，跨批同 md5 图片正确复用 COS 对象、累加 `ref_count`，不产生孤儿 COS 对象。

### D5: 空批次处理

**选择**: 本批解密后 `batch_decrypted` 为空（所有消息解密失败，或全为单聊 roomid 空被格式化排除）时，不 yield，继续下一批。generator 耗尽（`has_more=False`）时自然结束，调用方的 `async for` 退出。

**原因**: 与原「无新消息时 `return {}`」语义一致，只是 generator 用「不 yield 就结束」表达「无结果」。

### D6: 去除目标日期过滤（根治跨日边界丢消息 + 保证每批入库）

**选择**: `fetch_day` 与 `_group_by_date` 删除 `collect_targets` 参数及其过滤分支；`sync_task` 删除 `_build_target_dates_async`、删除 `target_dates` 查询与早退。

**根因论证**: 企微 SDK 的 `seq` 是全局单调递增增量游标。每次任务从历史最大 `last_seq` 向前拉，拉到的必然是「上次游标之后」的全部新消息，属于哪天由 `msgtime`（东八区）自然决定。在 seq 增量之上叠加「目标日期过滤」是反模式——它正是 `fix-chat-sync-cross-day-boundary` 修的跨日边界 bug 的根源（凌晨消息被 `not_in_target` 丢弃，但 seq 已推进，次日永久丢失）。该归档 change 用「把今天加入目标日期」打补丁，本 change 则根治：干脆不过滤，拉到即入库。

**对「每批必入库」的意义**: 上一轮观察到的「拉了 500 条没持久化」，根因就是这批消息全被 `not_in_target` 过滤导致 `batch_result` 为空、不 yield。去除过滤后，只要本批有解密成功的群聊消息，`_group_by_date` 必产出结果、必 yield、必入库。

**死代码清理**:
- `_build_target_dates_async`：删除后零调用。
- `get_missing_dates`（补拉窗口 `today-5~today-2` 未 success 的日期）：其补拉依赖「seq 可回退」的设想，但 seq 只能前进（`sync_task` 注释明确），实际补不到——已随目标日期去除而失效。
- `get_seq_before_date`：codegraph 显示原本就零调用者。
- 三者连同对应单元测试一并删除。

**保留 partial/success 的论证**: 任务每天 01:00 跑，只拉到当天凌晨段（白天段要等次日）。当天消息归当天、入 partial；次日 01:00 任务继续拉，补全前一天的白天段（upsert msgid 合并、delta 净增量防计数虚高），partial 翻转 success。这条链路不依赖目标日期过滤，去除后依然成立。

## Risks / Trade-offs

- **[sender 跨批重复查表]** 同一 sender 跨批出现时，每批都查一次表。→ 可接受，短 session 开销小；如需优化可后续引入 sender 结果缓存，但不在本 change 范围。
- **[图片跨批时序耦合]** 跨批同 md5 去重依赖「前批已 commit」的时序。→ `async for` 顺序执行天然保证；若未来改为并发批次，需重新评估该前提。
- **[异常时已提交批次保留但 tracker 可能不完整]** 第 N 批失败时，前 N-1 批已 commit，但对应日期的 tracker `last_seq` 可能低于实际入库消息的最大 seq。→ 与当前「全量一次写入失败则 tracker 无任何标记」相比，分批后至少已提交批次不丢；重跑时 `upsert` 合并 + `mark_collected` 增量累计保证不重复、不丢失。

## Migration Plan

1. 无需数据库迁移（表结构不变）
2. 无需配置变更
3. 部署后首次执行：已入库的 `(date, roomid)` 记录会因 `upsert` 合并语义正确累加，不会因分批而重复。
4. 回滚：恢复 `fetch_day` 全量返回 + `daily_chat_sync` 一次性入库。已入库的合并数据不受影响（读取端不感知写入是分批还是全量）。
