# 实施任务：LLM 重试递增超时 + 退避抖动

## 1. 后端

- [x] 1.1 `chat_analysis_report.py` 新增常量 `LLM_PER_ATTEMPT_TIMEOUTS=(60, 90, 120)` 与 `LLM_CLIENT_SAFETY_TIMEOUT`；`LLM_RETRY_BACKOFF_BASE` 0.5 → 1.0；`import random`
- [x] 1.2 `_invoke_with_retry` 改造：`asyncio.wait_for(coro_factory(), timeout=LLM_PER_ATTEMPT_TIMEOUTS[min(attempt, len-1)])` 控制递增超时；TimeoutError 按可重试处理；退避 `base*(attempt+1) + random.uniform(0, 0.5)`
- [x] 1.3 `_invoke_json` 用 `get_llm().bind(request_timeout=LLM_CLIENT_SAFETY_TIMEOUT)` 作底层安全网（仅本服务）

## 2. 后端测试

- [x] 2.1 单测：递增超时（首次超时、第二次成功，wait_for 捕获到 [60, 90]）— `test_invoke_with_retry_escalating_timeouts`
- [x] 2.2 单测：3 次都超时序列 (60,90,120)；4xx 不重试（既有用例） — `test_invoke_with_retry_all_timeouts_uses_escalating_sequence`
- [x] 2.3 单测：退避抖动（mock random.uniform，验证 1.1 / 2.3） — `test_invoke_with_retry_backoff_has_jitter`；`_build_structured_llm_mock` 补 `.bind(return_value=llm)`
- [x] 2.4 `pytest tests/unit/test_chat_analysis_report_service.py` 36 项全过
