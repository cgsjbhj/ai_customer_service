# 技术设计：LLM 并发降至 15 与推送时间改为 09:30

## Context

见 `proposal.md` — Why。当前实现事实：

- 并发上限是模块级常量 `LLM_CONCURRENCY = 200`
  （`backend/app/agents/chat_analysis_report/invoker.py:29`），`map_invoke` 内以
  `asyncio.Semaphore(LLM_CONCURRENCY)` 约束分块并发；既有 spec
  （`chat-analysis-llm-invoker`）要求 LLM 相关常量定义于该模块并导出，供 service 与测试引用。
- 推送任务是 `scheduler/chat_analysis/share_push_task.py` 的 `daily_chat_report_share_push`，
  `@task(hour="8", minute="30")`；调度器（`scheduler/scheduler.py:register_tasks`）每次启动时
  对每个注册任务先 `delete_task` 再 `add_task(replace_existing=True)`，Redis store 中同 id
  旧定义会被覆盖——改触发参数只需重启调度进程，无需人工清 Redis、无需进墓碑清单。
- 时间线基线（生产 2026-09-01 优化后实测）：299 次 LLM 调用 / 壁钟 394s @ 并发 200
  → 平均单调用 ≈ 200×394/299 ≈ 264s。

## Goals / Non-Goals

**Goals:**

- `LLM_CONCURRENCY` 200 → 15，仅数值变化，信号量机制、重试、二分兜底全部不动。
- 推送任务触发时间 08:30 → 09:30（`hour="9"`，minute 不变），任务 id/行为/开关语义不动。
- 所有引用旧值的注释与单测断言同步更新，保持文档与实现一致。

**Non-Goals:**

- 不把并发上限做成 `settings` 环境变量（本次为固定值调整，不为一次性调整引入新配置面）。
- 不改报告生成任务时间（03:00）、月报链式任务、分享签发/失效机制。
- 不改重试/超时/退避参数（`LLM_MAX_RETRIES`、`LLM_PER_ATTEMPT_TIMEOUTS` 等维持原值）。

## Decisions

1. **并发直改模块常量，不引入配置项**
   - 备选：新增 `CHAT_ANALYSIS_LLM_CONCURRENCY` env 配置。否决理由：既有 spec 明确定位该
     常量为 invoker 模块导出常量；当前无运行时动态调整需求，引入配置面增加部署变量与测试
     组合。若后续需要按环境差异化，再单开 change。
2. **推送时间只改 `hour` 触发参数**
   - `hour="8"` → `hour="9"`，minute="30" 不变。任务 id `daily_chat_report_share_push` 不变，
     因此不涉及 `_REMOVED_TASK_IDS` 墓碑机制；调度器重启时幂等重注册自然覆盖 Redis 中的
     旧 cron 定义。
3. **注释与断言全量同步**（避免实现与文档漂移）：
   - `invoker.py:29` 常量与行尾注释；
   - `share_push_task.py` 头注释 `@Desc`、`@task` 上方无、docstring「每日 08:30」共 2 处；
   - `scheduler/scheduler.py:154` 模块清单注释「（08:30，…）」；
   - `scripts/run_chat_report_share_push.py` 头注释「每日 08:30 定时任务」；
   - `tests/unit/test_chat_analysis_llm_invoker.py:102` `assert LLM_CONCURRENCY == 200` → `== 15`；
   - `tests/unit/test_share_tasks.py` 头注释与类 docstring 的 08:30 描述（无行为断言，
     因该测试全 mock 任务函数、不校验触发参数）。

## Risks / Trade-offs

- [生成壁钟耗时约放大 13 倍（394s → 估算 ~88min）] → 03:00 启动，预计 ~04:30 完成，
  距 09:30 推送余量约 5 小时；按 264s 均耗折算，09:30 前可容纳约 1300 次调用，当前
  299 次/日，余量充足。上线后以「聊天分析报告批处理完成」日志时间戳观测实际耗时。
- [若群量大幅增长或 `CHAT_ANALYSIS_MAX_LLM_ROOMS` 上调，生成可能逼近推送时刻] → 推送任务
  对「前一日 succeeded 报告」聚合，生成未完成时该时段缺席而非推送错数据；必要时回调并发
  或再后移推送时间。
- [并发 15 下 429 概率显著下降，但长尾块的重试窗口不变（600/900/1200s）] → 单块最坏路径
  耗时不变，总时长由并发度主导；无需调整超时表。
- [部署生效依赖进程重启] → 随常规发布滚动重启 api 与 scheduler 两个 Deployment；回滚即
  revert 后重启，调度器重注册旧 cron，无数据迁移。

## Migration Plan

1. 合并代码 → CI 全量 pytest 通过。
2. 随版本发布滚动重启 `gm-backend-api` 与 `gm-backend-scheduler`（scheduler 重启时覆盖
   Redis 中旧 08:30 触发定义）。
3. 次日验证：调度器日志确认推送任务 09:30 触发；报告生成完成时间戳在 09:30 前；
   grep「LLM 用量汇总」确认调用数不变（并发不影响调用量口径）。
