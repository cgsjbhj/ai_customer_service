# Tasks：LLM 并发降至 15 与推送时间改为 09:30

## 1. 并发上限调整

- [x] 1.1 修改 `backend/app/agents/chat_analysis_report/invoker.py:29` 的 `LLM_CONCURRENCY`
  由 200 改为 15，同步更新行尾注释说明；验证 `grep -n "LLM_CONCURRENCY" backend/app` 仅剩
  定义与 `map_invoke` 信号量两处引用且值一致
- [x] 1.2 更新 `backend/tests/unit/test_chat_analysis_llm_invoker.py` 中
  `assert LLM_CONCURRENCY == 200` 为 `== 15`；验证
  `cd backend && .venv/bin/python3 -m pytest tests/unit/test_chat_analysis_llm_invoker.py -v` 通过

## 2. 推送时间调整

- [x] 2.1 修改 `backend/scheduler/chat_analysis/share_push_task.py` 的 `@task` 触发参数
  `hour="8"` → `hour="9"`（minute="30" 不变），并同步头注释 `@Desc` 与 docstring 中的两处
  「08:30」为「09:30」；验证 `grep -rn "08:30" backend/scheduler backend/scripts` 无残留
- [x] 2.2 更新 `backend/scheduler/scheduler.py:154` 模块清单注释与
  `backend/scripts/run_chat_report_share_push.py` 头注释中的 08:30 描述为 09:30；验证
  `grep -rn "8点半\|08:30" backend --include="*.py"` 仅剩无关历史内容
- [x] 2.3 更新 `backend/tests/unit/test_share_tasks.py` 头注释与类 docstring 中的 08:30
  描述为 09:30；验证 `cd backend && .venv/bin/python3 -m pytest tests/unit/test_share_tasks.py -v` 通过

## 3. 回归与验证

- [x] 3.1 运行后端全量测试 `cd backend && .venv/bin/python3 -m pytest`，确认全部通过
  （含覆盖率阈值 70% 场景无回退）
  > 实际结果（2026-09-09）：996 passed / 1 failed，覆盖率 84.23%。唯一失败
  > `tests/unit/test_webhook_pipeline.py::TestEndpointDeferred::test_deferred_returns_placeholder`
  > 为**既有问题**：`config.py:215` 默认白名单非空（9e6fb93 恢复白名单后该测试即坏），
  > 测试漏 patch `WEBHOOK_IP_WHITELIST`。已用 git stash 取证：不含本变更改动同样失败，
  > 与本变更无关；经用户确认不修，留待相关负责人处理。本变更涉及的测试全部通过。
- [x] 3.2 本地起调度器冒烟：确认任务注册日志中 `daily_chat_report_share_push` 以
  hour=9/minute=30 注册且无注册报错（观测「定时任务注册完成」日志）
- [x] 3.3 归档前运行 `npx -y @fission-ai/openspec validate
  "chat-analysis-concurrency-and-push-time"` 确认 delta spec 校验通过
