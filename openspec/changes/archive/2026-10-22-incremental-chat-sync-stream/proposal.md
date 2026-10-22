# Proposal

## Why

聊天记录目前由 `daily_chat_sync` 每日 01:00 拉取一次（SDK 层本就是 seq 游标增量，只是触发器为每日 cron），消息要到次日才落库可见。后续规划「客户消息超过回复时效 → 企微应用推送提醒（自建应用 message/send，非群机器人 webhook）」，前提是采集改成分钟级增量，且把「采集」与「增量消息处理」解耦——否则处理逻辑只能耦合进 scheduler 进程，其耗时与异常会直接影响采集调度的稳定性。

## What Changes

- **采集高频化**：`daily_chat_sync`（每日 01:00 cron）改为 `incremental_chat_sync` interval 触发，默认 5 分钟、可配置（`CHAT_SYNC_INTERVAL_MINUTES`，最小值 1）；旧任务 id 加入 `_REMOVED_TASK_IDS` 墓碑，防止 Redis store 残留定义继续按旧 cron 触发。采集协议层零改动（seq 游标断点续拉天然支持任意频率）。
- **拆出全量成员同步**：`sync_all_known_members`（逐群调 `get_group_detail`，0.3s/群限频）从采集任务中移出，成为独立每日任务 `daily_member_sync`，从 `wecom_external_users` 已落库群全量刷新成员；分钟级采集轮只保留批内发送者按需补录。
- **群详情跨轮缓存**：`get_group_detail` 结果（dict 或 False）增加 Redis TTL 缓存，消除每轮对全部活跃群的重复调用（现状缓存仅存活于单次任务实例）。
- **增量事件流**：采集持久化成功后，将本批增量消息按 `(collect_date, roomid)` 粒度发布到新 Redis Stream（`FASTSTREAM_REDIS_URL`，遵循 `redis-stream-lifecycle` 的 MAXLEN~50000 + 消费后 XDEL 契约）。
- **占位消费者**：新增 `ChatIncrementalConsumer` 挂入现有 consumer 进程（FastStream + consumer group 拓扑），本期仅做结构化日志落一条，打通端到端链路并验证 at-least-once 行为；后续超时提醒作为该消费者的处理器叠加。
- **存储不变**：`chat_record_days`（date+roomid 一行、messages_json 数组）仍是唯一消息存储，报告（03:00）、导出、前端 API 零改动。JSON 整体读改写的写放大经评估可接受（活跃群单日消息量级下，5 分钟一轮的行重写开销远低于存储重构的迁移风险）。
- 超时提醒本身（配对判定、阈值、负责人路由、企微推送文案）为**后续独立变更**，不在本期范围。

## Capabilities

### New Capabilities

- `chat-incremental-stream`: 采集侧增量消息事件的发布契约（发布时机、事件粒度、载荷字段、at-least-once 语义、发布失败不阻断采集）与占位消费者的消费行为。

### Modified Capabilities

- `chat-record-sync`: 采集触发频率从每日 cron 改为可配置的分钟级 interval（含旧任务停用清理）；全量成员同步拆分为独立每日任务；群详情接口调用增加跨轮次缓存以适配高频触发。

## Impact

- **代码**：
  - `backend/scheduler/chat_sync/`：`sync_task.py` 拆分为 interval 采集任务 + 每日成员同步任务；`fetcher.py` 增加群详情 Redis 缓存；新增增量事件发布模块。
  - `backend/scheduler/scheduler.py`：`_TASK_MODULES` 追加新模块、`_REMOVED_TASK_IDS` 追加 `daily_chat_sync`。
  - `backend/consumer/`：`queue_names.py`、`redis_streams_adapter.py`（拓扑）、`main.py`（注册）、新消费者模块。
  - `backend/app/core/config.py`：新增 `CHAT_SYNC_INTERVAL_MINUTES`。
  - `utils/constants.py`：新增 stream/group 常量。
- **部署**：`gm-backend-scheduler` 与 consumer 进程无新依赖；生产可通过 env 调整拉取间隔。Redis（FASTSTREAM db1）新增一条 stream。
- **下游零影响**：聊天分析报告、导出、前端聊天记录 API 读取路径不变。
- **测试**：新增发布/消费/任务注册单测；适配既有 `test_scheduler.py`。
