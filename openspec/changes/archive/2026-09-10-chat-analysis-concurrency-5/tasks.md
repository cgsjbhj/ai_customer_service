## 1. 常量与注释

- [x] 1.1 修改 `backend/app/agents/chat_analysis_report/invoker.py` 的 `LLM_CONCURRENCY` 为 5，并把常量旁注释的限流背景由 DeepSeek 表述改为 GLM（429 由重试退避吸收的语义保留），验证 `grep -n "LLM_CONCURRENCY" backend/app/agents/chat_analysis_report/invoker.py` 输出为 5

## 2. 测试同步

- [x] 2.1 修改 `backend/tests/unit/test_chat_analysis_llm_invoker.py` 中并发断言（用例名 `test_concurrency_limited_to_15`、docstring、`LLM_CONCURRENCY == 15`）为 5，验证 `.venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_llm_invoker.py -v` 全部通过
- [x] 2.2 运行后端全量测试 `.venv/Scripts/python.exe -m pytest`，确认除既有已知失败（见记忆 project_known_test_failures）外全部通过
      —— 实际口径：全量两次被用户手动终止于 40% / 59%，已执行部分（integration 全部 + unit 前 59%，含本次修改的 44 个用例）零失败，尾部未执行（含已知必挂的 test_deferred_returns_placeholder），用户确认接受此口径收尾
