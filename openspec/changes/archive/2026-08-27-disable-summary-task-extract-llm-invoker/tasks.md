## 1. 停用每日群聊摘要定时任务

- [x] 1.1 `scheduler/scheduler.py`：从 `_TASK_MODULES` 移除 `scheduler.chat_summary.summary_task`，注释说明停用原因与恢复方式
- [x] 1.2 `scheduler/scheduler.py`：新增 `_REMOVED_TASK_IDS = ("daily_chat_summary",)`，`register_tasks()` 注册前对清单内 id 执行 `delete_task`（`contextlib.suppress(TaskLookupError)`）
- [x] 1.3 单元测试：断言注册清单不含 `daily_chat_summary`、清理逻辑对存在/不存在的残留 id 均正确（mock scheduler）
- [x] 1.4 修复墓碑清理无效缺陷（2026-08-19 生产事故）：asyncz 在 `scheduler.start()` 前调 `delete_task` 只搜进程内 pending 列表、够不到 Redis store，停用任务仍按 store 残留定义每日 03:00 触发。改为 `_purge_removed_task_defs()` 直连 redis 对 `asyncz:tasks`（hash）HDEL、`asyncz:run_times`（zset）ZREM；`cleanup_pending_file_records` 补入 `_REMOVED_TASK_IDS`；单测改为断言真实 redis 清理行为（原 mock 版测不到缺陷）

## 2. 抽取 LLM 调用模块 invoker

- [x] 2.1 新建 `app/agents/chat_analysis_report/invoker.py`：迁移 LLM 常量（`LLM_CONCURRENCY`/`LLM_MAX_RETRIES`/`LLM_PER_ATTEMPT_TIMEOUTS`/`LLM_CLIENT_SAFETY_TIMEOUT`/`LLM_RETRY_BACKOFF_BASE`/`CORRECTION_ERROR_BUDGET`/`MAX_TRANSCRIPT_CHARS`）与 `_NON_RETRYABLE_OUTPUT_ERRORS`
- [x] 2.2 迁移纯函数：`strip_code_fence`、`build_json_mode_system_prompt`、`split_transcript`（去 `self`，原样搬运）
- [x] 2.3 迁移 `invoke_with_retry`（重试策略不变）、`invoke_json`、`_plain_ainvoke_with_correction`、`_corrective_reinvoke` 为模块函数；`map_invoke` 增加 `report_date`/`time_slot` 关键字参数供日志
- [x] 2.4 `chat_analysis_report.py` 删除对应方法，全量替换调用点（含 `scripts/smoke_invoke_json.py`），全局 grep 验证无遗漏旧方法名
- [x] 2.5 迁移单测 `test_chat_analysis_report_invoke_json.py` → `test_chat_analysis_llm_invoker.py`（改 import/调用点，用例逻辑不变）；适配 `test_chat_analysis_report_service.py`

## 3. Token 用量日志

- [x] 3.1 `invoke_json` 改用 `with_structured_output(..., method="json_mode", include_raw=True)`：检查 `parsing_error` 保持原异常语义；从 raw AIMessage 读 `usage_metadata`（缺失时安全记 0）
- [x] 3.2 invoker 内实现 `UsageTracker`（累计 calls/input/output/total）；逐调用成功后输出含 label 与 token 数的 INFO 日志；plain ainvoke 路径同样记录
- [x] 3.3 `map_invoke` gather 完成后输出维度聚合日志；`process_slot` 结束时输出报告级汇总（全部维度 + 意图分类）
- [x] 3.4 单元测试：usage_metadata 提取与日志字段、缺失时降级不抛错、聚合/汇总数值正确

## 4. 六维分析分两批合并

- [x] 4.1 `app/agents/chat_analysis_report/schemas.py` 新增合并模型 `CustomerViewBatchResult`（demand/sentiment/segmentation）与 `IssueViewBatchResult`（service_quality/product_issues/risk），字段复用现有维度模型
- [x] 4.2 `app/agents/chat_analysis_report/prompts.py` 新增两批合并 prompt（拼接原维度 prompt，明确输出三段结构）
- [x] 4.3 service 重构 6 维调用：同一份 `chunks_text` 对两批各跑一次 `map_invoke`（可并行），从批量结果拆解出各维度模型，复用原 reduce 逻辑（`_filter_evidence`/来源反查/名称回填/`_consolidate_topics`/segmentation 去重）；删除各维度独立 map_invoke 调用
- [x] 4.4 失败降级验证：单 chunk 失败丢弃、整批失败输出空模型、两批互不影响（WARNING 日志记录失败批与维度）
- [x] 4.5 单元测试：每 chunk 调用次数 6→2（mock 断言 invoke 调用数）、结果拆解正确、报告输出结构与合并前一致

## 5. 超时/并发/JSON 约束参数调整

- [x] 5.1 invoker 常量：`LLM_PER_ATTEMPT_TIMEOUTS = (600, 900, 1200)`（10 倍），`LLM_CLIENT_SAFETY_TIMEOUT` 随之 = 1210，`LLM_CONCURRENCY = 200`；同步更新相关单测断言
- [x] 5.2 `build_json_mode_system_prompt` 强化 JSON 逐条规则（合法 JSON 对象/禁止围栏与解释/双引号转义/必须闭合）；SYSTEM_PROMPT 与两批合并 prompt 同步强调 JSON-only
- [x] 5.3 单元测试：新超时表与并发上限生效、system prompt 含逐条 JSON 规则断言

## 6. 全量验证

- [x] 6.1 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70` 全部通过
- [x] 6.2 全局 grep 确认无旧方法残留引用；`ruff format` 格式化
- [x] 6.3 用本地/预发跑一次报告生成，核对用量日志输出（逐调用/维度聚合/报告汇总）、JSON 输出错误率与报告内容正常

## 7. 部署层 LLM 总开关

- [x] 7.1 `app/core/config.py` 新增 `CHAT_ANALYSIS_LLM_ENABLED: bool = True`
- [x] 7.2 `scheduler/chat_analysis/report_task.py`：`skip_llm = not settings.CHAT_ANALYSIS_LLM_ENABLED` 透传 `process_date`，关闭时输出提示日志
- [x] 7.3 部署层暴露：`k8s/deployment-backend-scheduler.yaml` 与 `deploy/kubernetes/release/deployment-backend-scheduler.yaml` 的 scheduler 容器注入 `CHAT_ANALYSIS_LLM_ENABLED`（默认 "true"）；`.env.example` 补充说明
- [x] 7.4 单元测试：开关关闭时 skip_llm=True、开启时 False（mock 断言 process_date 参数）
