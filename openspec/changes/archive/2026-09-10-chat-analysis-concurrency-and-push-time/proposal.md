# 聊天分析报告：LLM 并发降至 15 与推送时间改为 09:30

## Why

每日 03:00 报告生成任务以 `LLM_CONCURRENCY = 200` 的瞬时大并发调用 DeepSeek，集中打出全部
map 分块请求，易触发限流（429）与重试风暴，对 API 配额与服务稳定性造成不必要压力。降并发
后单次报告生成壁钟耗时将拉长（估算从约 6.5 分钟升至约 1.5 小时量级），同时业务侧希望上午
上班后（09:30）收到报告推送，而非 08:30。本变更将并发降至 15、推送后移至 09:30，两者配套：
03:00 开始生成 + 预计 04:30 前后完成，09:30 推送仍留有约 5 小时余量。

## What Changes

- **LLM 并发上限 200 → 15**：`app/agents/chat_analysis_report/invoker.py` 模块常量
  `LLM_CONCURRENCY` 由 200 改为 15，`map_invoke` 信号量随之收紧；调用链路、重试与兜底逻辑
  不变，仅并发度变化。
- **报告分享链接推送时间 08:30 → 09:30**：`scheduler/chat_analysis/share_push_task.py`
  触发参数 `hour="8"` 改为 `hour="9"`（minute=30 不变），任务 ID 与行为不变。
- 同步修正所有引用旧值的代码注释（`scheduler/scheduler.py`、`share_push_task.py` 头注释与
  docstring、`scripts/run_chat_report_share_push.py`）与单测断言
  （`test_chat_analysis_llm_invoker.py` 的 `LLM_CONCURRENCY == 200` 断言）。
- 无破坏性 API 变更：不涉及 HTTP 接口、数据库结构与消息契约。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-llm-invoker`：Requirement「并发 map_reduce 分块调用」中并发上限由 200 改为
  15——信号量约束机制、失败块丢弃语义不变，仅数值变化。
- `chat-report-share`：Requirement「每日定时推送分享链接」中定时时间由每日 08:30
  （Asia/Shanghai）改为每日 09:30——开关、聚合、月报排除等其余要求不变。

## Impact

- **代码**：
  - `backend/app/agents/chat_analysis_report/invoker.py`（`LLM_CONCURRENCY` 常量）
  - `backend/scheduler/chat_analysis/share_push_task.py`（`@task` 触发参数 + 注释）
  - `backend/scheduler/scheduler.py:154`、`backend/scripts/run_chat_report_share_push.py`（注释）
- **测试**：`backend/tests/unit/test_chat_analysis_llm_invoker.py`（并发常量断言）、
  `backend/tests/unit/test_share_tasks.py`（注释中的时间描述）
- **运行时影响**：报告生成壁钟耗时显著拉长（03:00 任务预计 1~1.5 小时内完成）；DeepSeek
  瞬时并发压力与 429 重试概率下降；用户接收推送时间由 08:30 变为 09:30。
- **不受影响**：报告内容与质量口径、月报链式任务（生成后即时推送）、分享链接签发与失效
  机制、前端。
