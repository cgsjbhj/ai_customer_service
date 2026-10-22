# Tasks

> 本机 Windows 测试命令：`cd backend && .venv/Scripts/python.exe -m pytest ...`（WSL 下为 `.venv/bin/python3`）。新文件带项目注释头、Sphinx 文档字符串、typing 类型注解（见 backend/CLAUDE.md）。

## 1. 配置与常量

- [x] 1.1 `app/core/config.py` 新增 `CHAT_SYNC_INTERVAL_MINUTES: int = 5`（下限 1，注册时 clamp）与 `CHAT_SYNC_ROOM_DETAIL_TTL_SECONDS: int = 86400`，同步补 `.env.example` 注释；验证：`pytest tests/unit/test_config*.py`（如有）或 import settings 断言默认值
- [x] 1.2 `utils/constants.py` 新增 `CHAT_INCREMENTAL_STREAM = "chat_incremental_stream"`、`CHAT_INCREMENTAL_GROUP = "gm-chat-incremental-workers"`；`consumer/queue_names.py` 新增 `CHAT_INCREMENTAL_QUEUE = "chat_incremental"`；验证：`python -c` import 两模块无冲突

## 2. 数据层翻尾与群详情跨轮缓存

- [x] 2.1 `CollectionTrackerRepository` 新增 `flip_past_dates_to_success(today)`：单条 UPDATE 翻转 `collect_date < today AND status='partial'`，返回翻转行数；验证：新增 `tests/unit/test_collection_tracker_flip.py` 覆盖「历史 partial 翻转 / 当天 partial 不动 / 已 success 不变」
- [x] 2.2 `ChatFetcher` 注入群详情 Redis 缓存（新建 `scheduler/chat_sync/room_detail_cache.py`，键 `chat_sync:room_detail:{roomid}`，值为详情 JSON 或哨兵 `"__false__"`，TTL 取 1.1 配置项；dict 与 False 均缓存；进程内 `_room_detail_cache` 保留为同轮一级缓存，取详情统一走 `_get_room_detail`）；验证：新增 `tests/unit/test_room_detail_cache.py` 覆盖「命中不调 API / 未命中调 API 并回写两级缓存 / False 哨兵降级 / TTL 参数 / 异常不抛」

## 3. 事件发布器

- [x] 3.1 新建 `scheduler/chat_sync/increment_publisher.py`：`IncrementPublisher`（惰性建任务级 `AIORedis.from_url(FASTSTREAM_REDIS_URL)`；`publish_batch(messages_by_date, last_seq)` 按 `(collect_date, roomid)` 重组，逐群 `xadd(CHAT_INCREMENTAL_STREAM, {"data": json.dumps(event)}, maxlen=STREAM_MAXLEN, approximate=True)`，事件含 `collect_date/roomid/room_name/messages/last_seq/published_at`；单事件异常仅 warning 不上抛；`close()` 幂等；空批不发布）；验证：`tests/unit/test_increment_publisher.py` 覆盖「分组粒度与载荷字段 / xadd maxlen 参数 / Redis 异常吞掉且继续 / 空批零调用 / close 幂等」

## 4. 采集任务拆分与注册

- [x] 4.1 `sync_task.py` 改造为 `incremental_chat_sync`（`@task(id="incremental_chat_sync", trigger="interval", minutes=max(1, settings.CHAT_SYNC_INTERVAL_MINUTES), needs_db=False)`）：逐批「拉取 → 图片元数据 → 持久化 → publisher.publish_batch」，收尾执行 `flip_past_dates_to_success`（零消息轮也执行），移除全量成员同步；验证：`tests/unit/test_incremental_chat_sync_task.py` 断言「持久化后发布、收尾翻尾、不调成员同步、零消息轮仍翻尾、配置缺失短路」
- [x] 4.2 新建 `scheduler/chat_sync/member_sync.py`：从 `fetcher.sync_all_known_members` 迁出模块级 `sync_known_room_members`（限频 0.3s/群、跳败、`update_existing` 语义不变）；新建 `daily_member_sync` 任务（cron 01:05，仅构建 `WeworkAPI`，不初始化 C-SDK/RSA）。**实施修正：已知群来源由 `wecom_external_users`（不存 roomid，设计误判）改为 `ChatRecordRepository.list_recent_roomids(since)`（chat_record_days 近 30 天 distinct roomid，与物理清理窗口对齐）**；验证：`tests/unit/test_member_sync.py` 断言「近 30 天窗口取群 / 逐群 upsert / 详情 False 跳过 / 异常降级缓存 / 空群短路」
- [x] 4.3 `scheduler/scheduler.py`：`_TASK_MODULES` 追加 `scheduler.chat_sync.member_sync`，`_REMOVED_TASK_IDS` 追加 `"daily_chat_sync"`；适配 `tests/unit/test_scheduler.py`（interval trigger_args、cron 01:05、注册与不注册断言）；`tests/unit/test_rerun_task.py` 经核查用合成 spec（不触真实注册表），无需改动；验证：`pytest tests/unit/test_scheduler.py tests/unit/test_rerun_task.py -v`

## 5. 消费端占位消费者

- [x] 5.1 新建 `consumer/chat_incremental_consumer.py`：`ChatIncrementalConsumer(BaseConsumer)`（`max_workers=2`；`unpack_message` 按惯例 `json.loads` + 必填字段 `collect_date/roomid/messages/last_seq` 校验，非法抛 `ValueError` → DROP；`process_message` 输出结构化日志摘要，无业务写入）；验证：`tests/unit/test_chat_incremental_consumer.py` 覆盖「合法载荷 SUCCESS / 契约违规拒绝 / 损坏载荷 DROP / 重复投递幂等」
- [x] 5.2 `redis_streams_adapter.build_redis_stream_topologies` 增加 `chat_incremental` 映射（polling 5000ms）；`consumer/main.py` 的 `build_app()` 注册新消费者、`_purge_stale_pending` targets 追加新 stream/group；验证：`tests/unit/test_consumer_main.py`（订阅数 4→5 + pair 覆盖 + purge 4 stream）与 `tests/unit/test_redis_streams_adapter.py`（五拓扑断言）更新后通过

## 6. 集成验证

- [x] 6.1 全量后端测试 + 覆盖率达标：**2026-10-19 通过——1172 passed，覆盖率 85.49%（门槛 70%），exit 0；无任何失败（历史已知失败 test_deferred_returns_placeholder 本次亦通过）**
- [x] 6.2 端到端冒烟：**本地完整半链路通过**（XADD → XREADGROUP → 真实 `ChatIncrementalConsumer.consume()` 返回 SUCCESS → XACK+XDEL，本地 Redis db1）；「采集→发布」半链路需企微 C-SDK 仅能部署后验证；生产 Redis 6379 实测未对集群外暴露（30432 可达排除网络问题），协议级冒烟增量价值低不再绕道跳板。验证记录见 `smoke-verification.md`（含部署后验证清单）
