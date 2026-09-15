# Tasks: 修复 webhook 机器人名剥离配置错配与 LLM 断上下文

## 1. 配置修正

- [x] 1.1 `backend/app/core/config.py`: `WEBHOOK_ROBOT_CONFIG` 默认值 `robot_name` 由「客服小助手」改为「麦闪闪2」

## 2. 消费者上下文

- [x] 2.1 `backend/consumer/webhook_agent_consumer.py`: 新增 `_load_history(session_id)`（无锁 SELECT, messages_json 中 answer 非空项映射为 {"question","answer"}, 会话不存在返回空列表）; `process_message` 在 call_agent 前加载并传入 history; 删除载荷解包处死代码 `history = task.get("history", [])`
- [x] 2.2 单元测试（`tests/unit/test_webhook_agent_consumer.py`）: _load_history 空会话→[]、含未回答项→仅已回答项; process_message 断言 call_agent 收到的 history 参数
- [x] 2.3 既有消费者用例适配（统一补 `_load_history` patch）

## 3. @剥离用例同步

- [x] 3.1 `tests/integration/test_webhook_api.py`: @剥离用例消息前缀由 `@客服小助手` 改为 `@麦闪闪2`（4 处）

## 4. 回归

- [x] 4.1 按用户指示跳过全量回归（2026-09-15, OrbStack 休眠 DB 不可用）; 已完成: 单文件单测 29 passed (test_webhook_agent_consumer + test_mention_parser, 无 DB 依赖) + ruff format/check 全过。test_webhook_api 集成用例已同步改名但本轮未执行, 提交/部署前须补跑全量
