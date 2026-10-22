# Design

## Context

当前采集链路：`daily_chat_sync`（asyncz cron 每日 01:00，`scheduler/chat_sync/sync_task.py`）→ 每次运行全新初始化 C-SDK + RSA + `WeworkAPI` → `ChatFetcher.fetch_day(last_seq)` 按 seq 游标批量增量拉取（协议层与频率无关）→ `ChatPersister.persist_by_date` 按 `(collect_date, roomid)` upsert 进 `chat_record_days`（messages_json 数组 msgid 去重合并）→ 收尾全量成员同步（逐群 `get_group_detail`，0.3s/群限频）。

关键约束：

- 游标在 `collection_tracker.last_seq`（全局 MAX），断点续拉天然支持任意频率。
- 03:00 聊天分析报告（`chat_analysis_report._load_group_records`）经 `list_completed_by_date` 按 `CollectionTracker.status == 'success'` 过滤数据——状态机的跨日翻转语义必须在高频化后保持，否则静默日报告为空（回归）。
- 群详情结果缓存是 `ChatFetcher` 实例属性，随任务结束销毁——高频化后每轮对全部活跃群重复调 API 不可接受。
- 事件通道基础设施现成：生产者 `xadd(stream, {"data": json.dumps(payload)}, maxlen=STREAM_MAXLEN, approximate=True)`（`knowledge_service.py:217` 惯例）；消费者侧 FastStream + `RedisStreamsAdapter` 拓扑 + `BaseConsumer` 模板（unpack 校验抛 `ValueError` → DROP）。
- 调度任务停用有墓碑机制（`scheduler.py:_purge_removed_task_defs` 直连 Redis HDEL/ZREM）。

## Goals / Non-Goals

**Goals:**

- 采集从每日一轮改为分钟级 interval（默认 5 分钟、可配置），采集语义（范围/过滤/标记/持久化）零变化。
- 采集与增量消息处理解耦：DB 持久化成功后发布事件到 Redis Stream，消费者进程订阅，本期打通端到端链路（占位消费者）。
- 高频化后的三个配套修正：全量成员同步拆出每日任务、群详情跨轮 Redis 缓存、采集进度「翻尾」保证 partial/success 语义不回归。

**Non-Goals:**

- 超时提醒本体（配对判定状态机、阈值配置、负责人路由、企微应用推送文案）——后续独立变更，仅保证其可在占位消费者内叠加。
- 存储重构（消息级明细表 / `chat_record_days` 拆分）——报告/导出/前端 API 均读现表，本期不动。
- 事件发布的严格不丢（transactional outbox）——DB 为唯一存储，事件缺口可容忍。
- fetcher 常驻进程化 / SDK 连接复用——每轮 init 开销量级可接受，先不引入常驻状态。

## Decisions

### D1. 新任务 id + 墓碑停用，而非沿用旧 id 改触发器

`incremental_chat_sync`（`trigger="interval"`, `minutes=max(1, settings.CHAT_SYNC_INTERVAL_MINUTES)`）注册进 `_TASK_MODULES`；`daily_chat_sync` 加入 `_REMOVED_TASK_IDS` 墓碑。

理由：`register_tasks` 虽然每次启动幂等 delete+add（同 id 改触发器也能生效），但新旧语义差异大，新 id 让回滚与日志可辨识；墓碑机制现成，杜绝 Redis store 残留旧 cron 定义双触发。

备选：同 id 替换触发器——少一行墓碑，但回滚到旧版本时 interval 定义残留继续触发，排查成本更高。

### D2. `sync_task.py` 拆为「公共装配 + 两个任务」

- 公共装配函数（模块内）：加载 env 配置、构建 SDK/RSA/Decryptor/API/Fetcher/Persister（现 `daily_chat_sync` 主体逻辑前半段提函数复用）。
- `incremental_chat_sync`（interval，`needs_db=False` 保持）：装配 → 读游标 → 逐批（拉取 → 图片元数据 → 持久化 → **发布事件**）→ **收尾翻尾**。不再调用 `sync_all_known_members`。
- `daily_member_sync`（cron 01:05，`needs_db=False`）：仅构建 `WeworkAPI`（无需 C-SDK/RSA——成员同步只用 REST API + repo），已知群取 `chat_record_days` 近 30 天 distinct roomid（实施修正：`wecom_external_users` 表不存 roomid，原设计误判；经 `ChatRecordRepository.list_recent_roomids` 查询，与 30 天物理清理窗口对齐），逐群刷新成员（复用现 `fetcher.sync_all_known_members` 的循环体，抽为 `scheduler/chat_sync/member_sync.py` 模块级函数，限频与跳败语义不变）。

理由：成员同步是纯 REST+DB 流程，不应为它初始化 C-SDK；抽模块函数后两个任务各自组装最小依赖。

### D3. 群详情跨轮缓存放应用 Redis（db0），fetcher 注入式

`ChatFetcher` 增加可选缓存依赖：`app/core/redis.py` 的 `RedisClient`（应用 Redis db0，与 FASTSTREAM db1 分离），键 `chat_sync:room_detail:{roomid}`，值为群详情 dict 的 JSON 或哨兵 `"__false__"`，TTL `CHAT_SYNC_ROOM_DETAIL_TTL_SECONDS`（默认 86400，配置项）。`_ensure_known_rooms` / `_resolve_senders` 的取详情路径改为「缓存 → 未命中调 API → 回写」，进程内 `_room_detail_cache` 保留为同轮二级缓存。失败结果（False）同样入缓存，与现场调用失败的降级语义一致。

理由：调度器重启、多副本场景下 Redis 缓存仍有效；应用数据归应用 Redis。备选：进程内常驻 LRU——重启即失效，首轮仍全量打 API，不达目的。

### D4. 事件发布器：任务级连接、按 (collect_date, roomid) 粒度、失败不阻断

`scheduler/chat_sync/increment_publisher.py`：`IncrementPublisher` 持有一个任务生命周期内的 `AIORedis`（`FASTSTREAM_REDIS_URL`，任务收尾 `aclose`），`publish_batch(messages_by_date, last_seq)` 将本批消息按 room 重组后逐群 `xadd(CHAT_INCREMENTAL_STREAM, {"data": json.dumps(event)}, maxlen=STREAM_MAXLEN, approximate=True)`。

事件结构：`{collect_date, roomid, room_name, messages: [...], last_seq, published_at}`（消息项沿用 `MessageDecryptor._format` + sender 标记后的完整结构）。

调用点：`persist_by_date` 成功返回后（同一批循环内）。单事件发布异常仅记 warning 日志、继续下一事件——发布器绝不向上抛（spec：发布失败不阻断采集）。

备选：每事件建连（knowledge 单发惯例）——一轮几十个事件建连几十次浪费；任务级连接折中且无需常驻。

### D5. 消费端完全复用现有拓扑四件套

- `utils/constants.py`：`CHAT_INCREMENTAL_STREAM = "chat_incremental_stream"`、`CHAT_INCREMENTAL_GROUP = "gm-chat-incremental-workers"`。
- `consumer/queue_names.py`：`CHAT_INCREMENTAL_QUEUE = "chat_incremental"`。
- `redis_streams_adapter.build_redis_stream_topologies`：新增映射（polling 沿用 5000ms）。
- `consumer/chat_incremental_consumer.py`：`ChatIncrementalConsumer(BaseConsumer)`，`max_workers=2`；`unpack_message` 按既有惯例 `json.loads` + 必填字段校验（collect_date/roomid/messages/last_seq）抛 `ValueError` → DROP；`process_message` 输出结构化日志（roomid/room_name/collect_date/条数/last_seq），无业务写入。
- `consumer/main.py`：`build_app()` 注册 + `_purge_stale_pending` targets 追加。

理由：与既有四条流（task/persist/knowledge_import/webhook）完全同构，MAXLEN/XDEL/重投语义由 adapter 与 `redis-stream-lifecycle` 契约覆盖，零新机制。

### D6. 「翻尾」步骤：每轮收尾批量翻转历史日期

`CollectionTrackerRepository` 新增 `flip_past_dates_to_success(today)`：单条 `UPDATE collection_tracker SET status='success' WHERE collect_date < :today AND status='partial'`。`incremental_chat_sync` 在**全部批次拉取持久化完成后**（含零消息轮）执行一次。

理由：高频化后「次日重采翻转 success」不再必然发生（跨日后可能再无该日期消息）。翻尾放在拉取收尾的安全性依据：游标断点续拉保证宕机重启后从旧游标补齐积压，收尾时该拉的消息都已落库，翻转不会把残缺日误标 success。每 5 分钟一条 UPDATE，成本可忽略。

### D7. 存储与写放大维持现状

`chat_record_days` 不动。写放大评估：活跃群单日 messages_json 数百条（数百 KB 内），每 5 分钟一次整行 UPDATE ≈ 288 次/日/活跃群行，PostgreSQL MVCC 可承受；30 天物理清理任务已有。备选（消息级明细表）迁移面覆盖报告/导出/前端 API，收益（省去 JSON 重写）不抵风险，明确不做——若后续量级恶化再立项。

补充依据（增量写入正确性与后续超时提醒的关系）：JSON 整行读改写只是**落档**动作，增量性由两条独立轴保证——采集轴（seq 游标与消息同事务推进=不丢、msgid 去重合并=不重、msgtime 重排=不乱序、单写者无并发覆盖）与处理轴（超时提醒消费事件流的增量批，不回查 JSON）。JSON 的角色是档案 + 状态重建兜底源（提醒处理器的 Redis 未决状态丢失时，按天读行重放配对算法即可重建——「一天一群一行」恰是该场景优势）。未来若需消息级存储，为同一 stream 新增消费者组写入即可，采集侧不动。

## Risks / Trade-offs

- [每轮 C-SDK init + token 获取开销] → 288 次/日、单次百毫秒级，可接受；成瓶颈再常驻化（Non-Goal 已声明）。
- [persist 成功与 xadd 之间进程崩溃 → 事件缺口] → 消息不丢（DB 为唯一存储），占位消费者无状态，后续超时提醒处理器需容忍缺口（可从 DB 兜底重放）；严格不丢需 outbox，明确不做。
- [翻尾把宕机期间的残缺日误标 success] → 翻尾仅在整轮拉取收尾执行；游标未推进则重启后补齐积压，收尾时数据已完整。残余风险：企微存档侧本身漏消息（上游问题，与频率无关）。
- [wecom_external_users 群集合漂移（新群未入库）] → 每日全量任务只刷已落库群；新群首现走批内按需补录（既有行为），随后自然纳入次日全量。
- [interval 触发与长任务重叠] → `max_instances=1` 单实例互斥 + `coalesce=True` 合并漏触发，沿用调度器全局 task_defaults。
- [回滚到旧版后 interval 任务残留触发] → 见 Migration Plan 回滚步骤，手动清 `asyncz:tasks`/`asyncz:run_times` 中 `incremental_chat_sync`（方法同墓碑清理，db1）。

## Migration Plan

1. **部署顺序**：先发 consumer 进程（新订阅就绪，FastStream 自动 XGROUP CREATE），再发 scheduler（开始按 interval 采集并发布）。颠倒亦无碍——消费者未就绪时事件积压在 stream，就绪后追平（MAXLEN 兜底）。
2. **发布配置**：`gm-backend-scheduler` env 无必填新增（`CHAT_SYNC_INTERVAL_MINUTES` 默认 5、TTL 默认 86400）；生产如需调整再配 env。
3. **验证**：观察调度器日志「定时任务完成: id=incremental_chat_sync」周期 ≈ 5 分钟；consumer 日志出现占位消费摘要；`collection_tracker` 当日 partial、昨日 success；次日 03:00 报告数据完整（重点回归项）。
4. **回滚**：还原 scheduler 镜像至旧版后，旧 `daily_chat_sync` 重新注册（幂等 delete+add），但 Redis store（db1）中 `incremental_chat_sync` 定义残留会继续 interval 触发——需手动清理：`HDEL asyncz:tasks incremental_chat_sync` + `ZREM asyncz:run_times incremental_chat_sync`（容器内无 redis-cli，用 `/dev/tcp` + RESP 内联命令，方法同 2026-08 墓碑排查）。consumer 侧回滚随镜像还原即可，stream 残条由 MAXLEN 自然挤出。

## Open Questions

（无——超时提醒的判定阈值、通知对象、推送文案属后续变更的设计输入，不影响本期结构与任务拆分。）
