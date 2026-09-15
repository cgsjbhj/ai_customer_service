# Tasks: 延长 webhook 会话映射 TTL 至 10 分钟并在回复时刷新

## 1. Redis 基础设施

- [x] 1.1 新增 `backend/app/core/lua_scripts/webhook_session.lua`（GET 命中→EXPIRE 续期返回既有值；未命中→SET 候选值 EX TTL 并返回候选值）
- [x] 1.2 `backend/app/core/redis.py` 新增 `expire(key, ttl) -> bool` 方法（`@_async_reconnect_decorator`，Sphinx 文档字符串，与 get/set 同层）

## 2. 接入侧: webhook_service

- [x] 2.1 `backend/app/services/webhook_service.py`: `_SESSION_TTL` 90→600；`resolve_session` 重写为预生成候选 uuid → `execute_lua_script("webhook_session", key, _SESSION_TTL, candidate)` → 返回脚本结果；结果为 `False`/非 str 时抛 RuntimeError（fail-loud，不降级）
- [x] 2.2 新增 `WebhookService.refresh_session_ttl(conversation_id) -> bool`: 组装 `_SESSION_KEY` 后调用 `redis_client.expire(key, _SESSION_TTL)` 返回是否续期成功
- [x] 2.3 单元测试（新增 `tests/unit/test_webhook_service.py`）: resolve_session 命中返回脚本既有值、miss 返回候选值、脚本失败抛错且断言传参（key/TTL/候选 uuid）；refresh_session_ttl 正确传 key 与 TTL

## 3. 回复侧: webhook_agent_consumer

- [x] 3.1 `backend/consumer/webhook_agent_consumer.py`: `process_message` 回发尝试完成后（send_ok True/False 汇合处、末条日志前）调用 `WebhookService().refresh_session_ttl(conversation_id)`，整体 try/except 仅记日志（异常 MUST NOT 外抛，防 RETRY 重复落库）
- [x] 3.2 单元测试（`tests/unit/test_webhook_agent_consumer.py` 新增 TestReplyRefresh, 并为走到刷新点的既有用例补 WebhookService patch）: 回发成功后调用刷新；回发业务失败（send_ok=False）仍调用刷新；刷新抛异常时消费仍 SUCCESS 终态；回发异常（PermanentConsumerError）路径不调用刷新

## 4. 既有测试适配与回归

- [x] 4.1 `tests/integration/test_webhook_api.py`: redis mock 由 get/set 改为 `execute_lua_script` mock（返回固定 session_id）+ patch 改 new=AsyncMock 直返客户端，全部 webhook 用例回归通过
- [x] 4.2 全量测试: `cd backend && .venv/bin/python3 -m pytest` 1029 passed / 覆盖率 84.36%（门槛 70%）；ruff format 改动文件零变更、ruff check 改动文件 All checks passed（全仓 24 个报错均为本次未触碰文件的存量债）

## 5. 评审整改 (双轮 code-review CHANGES_REQUESTED)

- [x] 5.1 `consumer/webhook_agent_consumer.py` `_write_conversation`: SELECT 加 `.with_for_update()`（对齐 repositories 行锁写法治丢失更新）；INSERT 包 `begin_nested()` savepoint，撞 `IntegrityError` 回退重查追加（并发首条不吞回复）
- [x] 5.2 Lua 行为级测试（真实 Redis, 不可达自动 skip）: miss 建映射返回候选值、命中续期（TTL 断言）、过期后新值不复活、并发 resolve 收敛同 session_id
- [x] 5.3 消费者并发交错测试: 首查 miss→INSERT IntegrityError→重查追加不丢回复、SELECT 带 FOR UPDATE 断言；既有 TestWriteConversation 用例适配 begin_nested mock
- [x] 5.4 整改后全量回归: pytest 1036 passed / 0 skipped / 覆盖率 84.71%（门槛 70%）; ruff format+check 改动文件全过
