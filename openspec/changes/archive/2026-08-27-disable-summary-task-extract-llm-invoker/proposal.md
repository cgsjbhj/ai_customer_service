# 变更提案：停用每日群聊摘要定时任务 + 抽取聊天分析报告 LLM 调用模块

## Why

每日群聊摘要定时任务（`daily_chat_summary`）已不再需要自动执行；同时聊天分析报告服务（`chat_analysis_report.py`，1833 行）中 LLM 调用逻辑（重试、json_mode 三层兜底、并发 map_reduce）与业务编排混杂，难以独立测试与复用，需要抽出为独立模块。另外，定时任务定义持久化在 RedisStore 中，仅从模块清单移除并不能阻止旧任务继续触发，需要配套的残留清理机制。

**Token 用量问题**：6 个分析维度（诉求/情绪/服务效果/产品问题/风险/客户分层）各自把同一份 full_transcript 完整重发一遍（transcript 36k 字符时 18 次调用 × 12k 字符，~83% 输入为重复），且无任何真实 token 用量观测手段（402 余额耗尽才发现问题），需要维度合并调用降低用量并增加用量日志。

## What Changes

- 从 `scheduler/scheduler.py` 的 `_TASK_MODULES` 移除 `scheduler.chat_summary.summary_task`（每日群聊摘要定时任务停用；service/repository/models/手动脚本/测试代码保留，可恢复）
- `register_tasks()` 增加遗留任务清理：对 `_REMOVED_TASK_IDS`（含 `daily_chat_summary`）执行 `delete_task`，一次性清掉 Redis store 中的残留任务定义
- 新建 `app/agents/chat_analysis_report/invoker.py`：迁移 `ChatAnalysisReportService` 中全部 LLM 调用相关代码（常量、`invoke_with_retry`、`invoke_json`、plain ainvoke 兜底 + 纠错、`map_invoke` 并发 map_reduce、围栏归一化、transcript 切分）
- `chat_analysis_report.py` 删除对应方法，改为调用 invoker 模块函数；行为完全不变（纯搬迁重构）
- **Token 用量日志**：invoker 层从 LLM 响应的 `usage_metadata` 提取真实 token 用量，逐调用记录 + 按维度聚合 + 报告级汇总日志
- **维度合并调用**：6 个分析维度从 6 次独立 map_reduce 合并为 2 批（客户视角批：诉求+情绪+客户分层；问题视角批：服务效果+产品问题+风险），同一份 transcript 每 chunk 只发 2 次而非 6 次，输入 token 减少约 2/3
- **强化 JSON 输出约束**：线上日志大量 json_mode 输出/解析错误（漏闭合引号、围栏包裹等）— 在 system prompt 与 schema 注入中显式强化 JSON 格式规则（合法 JSON 对象、禁止围栏/解释/前后缀、字符串双引号转义）
- **超时扩大 10 倍**：`LLM_PER_ATTEMPT_TIMEOUTS` 60/90/120s → 600/900/1200s，客户端安全网超时同步调整为 1210s（诉求维度单次生成实测超 120s）
- **并发扩大**：`LLM_CONCURRENCY` 50 → 200，多协程并行发送请求，缩短整批报告生成耗时
- **部署层 LLM 总开关**：新增 `CHAT_ANALYSIS_LLM_ENABLED` 配置（scheduler deployment 注入 env），`false` 时定时任务以 `skip_llm=True` 运行 — 不动 `LLM_API_KEY`（必填项，缺失导致启动失败且被其他 LLM 使用方共享）即可在部署层启停聊天分析的大模型调用，代码能力完整保留
- 单测迁移：`tests/unit/test_chat_analysis_report_invoke_json.py` 改为针对 invoker 模块；service 相关测试适配；新增用量日志与维度合并的单元测试

## Capabilities

### New Capabilities

- `chat-analysis-llm-invoker`: 聊天分析报告专用 LLM 调用模块 — 定义 json_mode 结构化调用、瞬态错误重试（递增超时 + 抖动退避）、plain ainvoke + 纠错兜底、并发 map_reduce、token 用量提取与记录的行为契约
- `chat-analysis-llm-usage`: LLM 用量观测与优化 — 定义逐调用/按维度/报告级用量日志格式，以及 6 维分析分两批合并调用的行为契约
- `scheduler-task-removal`: 定时任务停用机制 — 定义任务从模块注册清单移除后，Redis store 中残留任务定义必须被清理，避免已停用任务继续触发

### Modified Capabilities

（无 — `llm-client` 规范描述的是底层 `LLMClient` 单例/SDK 重试，本次不改动其行为；群聊摘要的 service 层规范不受定时停用影响）

## Impact

- **代码**：
  - `backend/scheduler/scheduler.py`（`_TASK_MODULES` 移除一项 + 新增 `_REMOVED_TASK_IDS` 清理逻辑）
  - `backend/app/agents/chat_analysis_report/invoker.py`（新增）
  - `backend/app/services/chat_analysis_report.py`（删除 LLM 方法，改 import 调用）
  - `backend/tests/unit/test_chat_analysis_report_invoke_json.py`、`test_chat_analysis_report_service.py`（适配）
- **运行时**：调度器进程部署后不再每日 03:00 执行群聊摘要批处理；首次启动时清理 Redis 中的 `daily_chat_summary` 任务记录
- **不受影响**：群聊摘要的 API/service/repository/DB 数据、意图分类与配对落库逻辑、各维度输出的 Pydantic 契约（报告内容结构不变）、前端
- **行为变化**：6 维分析从 6 次独立 map_reduce 改为 2 批合并调用（输入 token 减约 2/3），报告最终内容语义不变
