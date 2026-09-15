# 变更: 延长 webhook 会话映射 TTL 至 10 分钟并在回复时刷新

## Why

群聊 webhook 场景下，`conversationId → session_id` 的 Redis 映射 TTL 仅 90 秒，群内两次发言间隔超过 90 秒映射即过期，下一条消息生成全新 session_id，`_write_conversation` 按 session_id 查不到会话就新建一行——同一群裂出多个会话。生产 conversations 表导出数据已实证：同一群（conversation_id 相同）在 20:31/20:33/20:35 三条消息裂成 3 个会话（间隔 88.25s/120.7s，其中 88.25s 间隔因 LLM 处理耗时偏移实际到达间隔已超 90s）。群客服"看到回复→思考→追问"的节奏普遍超过 90 秒，历史上下文频繁断裂，机器人失忆。

## What Changes

- 会话映射 TTL 从 90 秒延长至 600 秒（10 分钟）。
- 接入侧 `resolve_session` 改为 Lua 脚本原子执行（命中续期 / 未命中建映射一次完成），消除现有 GET→SET 两步实现的竞态：① GET 与 SET 之间 key 过期导致无条件 SET 复活旧 session_id；② 并发首条消息双双 miss 各自生成不同 uuid，同群瞬间裂成两个会话。
- 回复侧新增 TTL 刷新：消费者回发完成后（业务成功与业务失败两路径均覆盖）刷新该群映射 TTL，使计时锚点后移到"最后一次回复"。刷新仅续期不复活（key 已过期则不重建）；刷新的 Redis 异常只记日志不外抛（落库已完成，外抛会触发 RETRY 导致重复落库重复回发，违反 webhook-agent-consumer 全路径零 RETRY 的既有要求）。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `send-message-webhook`: 「send_message Webhook 模式」需求中会话映射行为变更——TTL 90→600 秒，映射解析改为 Lua 原子执行（命中续期/未命中创建），接入时刷新保持。
- `webhook-agent-consumer`: 「Agent 回复通过适配器回发」需求补充——回发完成后 SHALL 刷新会话映射 TTL（仅续期、异常不中断消费终态）。

## Impact

- `backend/app/services/webhook_service.py`: `_SESSION_TTL` 90→600；`resolve_session` 重写为调用 Lua 脚本；新增 `refresh_session_ttl`。
- `backend/app/core/lua_scripts/webhook_session.lua`: 新增（该目录当前不存在，本变更是项目 Lua 基础设施的首个使用者；`execute_lua_script` 自带磁盘懒加载 + NoScriptError 自动重载，WEB 与消费者进程均无需启动接线）。
- `backend/app/core/redis.py`: 新增 `expire(key, ttl)` 单命令方法（原生原子，非多操作不包 Lua）。
- `backend/consumer/webhook_agent_consumer.py`: `process_message` 回发后调用 TTL 刷新，异常吞掉。
- 测试：`tests/integration/test_webhook_api.py`（redis mock 由 get/set 改为 execute_lua_script）、`tests/unit/test_business_consumers.py`（新增刷新行为断言）、新增 webhook_service 单元测试。
