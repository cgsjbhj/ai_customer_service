## 1. 新建 LLMClient 核心模块

- [x] 1.1 创建 `app/core/llm_client.py`：文件头注释 + 导入依赖
- [x] 1.2 实现 `_async_retry_decorator` 装饰器（对 `APITimeoutError` / `APIConnectionError` / 5xx 重试）
- [x] 1.3 实现 `LLMClient` 类：`__new__` 单例 + `__init__` 参数存储 + `_init_client` 懒加载 + `ainvoke` 核心方法
- [x] 1.4 实现模块级工厂函数 `get_llm_client()` 和 `get_llm()`

## 2. 改造现有代码

- [x] 2.1 调整 `app/core/config.py`：`LLM_REQUEST_TIMEOUT` 默认值 30 → 120
- [x] 2.2 改造 `app/agents/llm.py:get_llm()`：改为通过 `LLMClient` 获取实例，保持接口不变

## 3. 测试

- [x] 3.1 新建 `tests/unit/test_llm_client.py`：单例去重、懒初始化、重试/非重试异常、超时配置
- [x] 3.2 更新 `tests/unit/test_llm.py`：确认 `get_llm()` 接口行为不变
- [x] 3.3 运行全量测试 `pytest --cov=app --cov-fail-under=70`，确保无回归（621 passed, 2 既有失败与本次无关）

## 4. 验证

- [x] 4.1 确认 `chat_analysis_report.py` 和 `group_daily_chat_summary.py` 通过 `get_llm()` 正常工作
- [x] 4.2 检查 ruff format + ruff check 通过
