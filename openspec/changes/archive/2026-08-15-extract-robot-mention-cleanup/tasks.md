## 1. 新增 MentionParser 解析类

- [x] 1.1 新增 `app/utils/mention_parser.py`，实现 `MentionParser.parse(content, robot_name, is_group_chat)`（`startswith` 前缀匹配 + `lstrip` 兼容带/不带空格，入参 `robot_name` 先 `strip()`），带项目注释头 + Sphinx 文档字符串 + typing 类型注解
- [x] 1.2 新增 `tests/unit/test_mention_parser.py`，覆盖：带空格、不带空格、多空格、@非本机器人、@不在开头、单聊、未配置机器人名、空内容、仅 @ 无正文、robot_name 带首尾空格、robot_name 互为前缀（@长名不误剥）、@名后紧跟非空格长名

## 2. 配置机器人名

- [x] 2.1 在 `app/core/config.py` 的 `WEBHOOK_ROBOT_CONFIG` 每个 robotKey 项新增 `robot_name` 字段；并在 `webhook_config` 初始化时校验各 robot_name 不互为前缀（fail-fast，Decision 13）

## 3. 建立 WebhookPipeline 责任链（共享基础）

- [x] 3.1 新增 `app/services/webhook_pipeline.py`：`StageResult`（CONTINUE/SHORT_CIRCUIT/DEFERRED）、`WebhookContext`（含 `user_id`=senderId 原值 int、`sender_name`=senderName，按 Decision 8 R/W 契约注释）、`WebhookStage`（ABC）、`WebhookPipeline`（有序 stage 列表 + `run` 循环）
- [x] 3.2 将 `WebhookService.handle_image_merge`、`WebhookService.publish_task` 逻辑内联为 `ImageMergeStage`、`PublishStage`，并从 `WebhookService` 删除（`handle_image_merge` 返回 None 语义映射为 `SHORT_CIRCUIT`）；`tests/unit/test_webhook_image_merge.py` 迁移为 `ImageMergeStage` 单测（Decision 10）
- [x] 3.3 在 `_send_message_webhook` 中构建 `WebhookContext` 并 `await pipeline.run(ctx)`，按 Decision 9 分流（SHORT_CIRCUIT/DEFERRED → 占位响应；CONTINUE → 成功响应）；白名单/resolve/resolve_session 保留在 endpoint，不进 pipeline（`match_user` 已删，见 7.9）
- [x] 3.4 新增 `tests/unit/test_webhook_pipeline.py`：覆盖 run 循环的 CONTINUE 透传、SHORT_CIRCUIT 短路、DEFERRED 返回该枚举、stage 列表顺序、endpoint 对 DEFERRED 的占位分流（Decision 9）

## 4. 实现 MentionStripStage 接入剥离

- [x] 4.1 新增 `MentionStripStage`（放 `app/services/webhook_pipeline.py`，与 pipeline 基础设施同模块，Decision 11），取 `ctx.config_entry.get("robot_name", "")` 调 `MentionParser.parse`（含 Decision 13 边界判定），剥后为空返回 `SHORT_CIRCUIT`
- [x] 4.2 在 pipeline 组装列表中，把 `MentionStripStage` 插在 `ImageMergeStage` 之后、`PublishStage` 之前

## 5. webhook 剥离集成测试

- [x] 5.1 在 `tests/integration/test_webhook_api.py` 补：群聊带 @ → 断言发布的 task 里 content 已剥离；仅 @（剥后空）→ 断言未发布任务；单聊 → 不剥离；并断言 task 载荷携带 senderId 对应的 `user_id`

## 6. 删除死代码

- [x] 6.1 删除 `app/api/endpoints/conversations.py` 中的 `_call_agent`（保留 `get_agent_graph` 供 `runner.call_agent` 使用）
- [x] 6.2 删除 `create_conversation` 端点 + `app/schemas/conversation.py` 中的 `CreateConversationRequest`
- [x] 6.3 删除前端 `frontend/src/api/modules/conversation.ts` 中的 `createConversation` 封装（连同其 import 清理）
- [x] 6.4 迁移 `tests/integration/test_conversations.py`：删除 `TestCreateConversation::test_create_success`；其余 7 处用 `/conversations/create` 造数的 setup 改走 `_send_message_jwt`（`POST /conversations/messages/send` 自动建会话）；确认 webhook 路径建会话由 `test_webhook_api.py`/`test_webhook_agent_consumer.py` 覆盖

## 7. 来源标记 client 与 senderId（落库）

- [x] 7.1 `app/core/config.py` 的 `WEBHOOK_ROBOT_CONFIG` 每个 robotKey 项新增 `client` 字段（字符串，如 `"yjy_wework"`）
- [x] 7.2 `app/schemas/webhook.py` 的 `WebhookTaskPayload` 新增 `client: str = ""`
- [x] 7.3 `app/services/webhook_service.py` 的 `publish_task` 新增 `client` 入参并写入 payload；`app/api/endpoints/conversations.py` 的 `_send_message_webhook` 取 `config_entry.get("client", "")` 传入
- [x] 7.4 `app/models/conversation.py` 的 `Conversation` 新增 `client` 列（`String(64)` 默认空，注释区分 `send_source`/`client_type`），生成 Alembic migration
- [x] 7.5 `consumer/webhook_agent_consumer.py` 的 `process_message` 读 `task.get("client", "")` 与 `task.get("user_id", 0)`，`_write_conversation` 建会话时 `client` 写 client、`user_id` 写 user_id（不再硬编码 0；JWT 路径 client 默认空）
- [x] 7.6 新增测试：`test_webhook_agent_consumer.py` 断言落库会话 `client` 与 `user_id`(=senderId) 正确；`test_webhook_api.py` 断言任务载荷带 `client` 与 senderId 对应 `user_id`
- [x] 7.7 `app/schemas/conversation.py` 的 `SendMessageRequest` 与 `app/schemas/webhook.py` 的 `WebhookRequest` 新增 `senderId` 字段（str，默认空）；`_send_message_webhook` 构造 `WebhookRequest` 透传 `senderId=req.senderId or ""`
- [x] 7.8 `WebhookContext.user_id` 承载 `int(senderId) if senderId else 0`（str→int，非数字兜底 0 记 warning）；`PublishStage` 写入 `WebhookTaskPayload.user_id`（类型保持 int，Decision 14）
- [x] 7.9 删除 `WebhookService.match_user` 及 `_send_message_webhook` 中 `await svc.match_user(req.senderName)` 调用；核对 `tests/unit/test_webhook_image_merge.py` 等引用并清理（Decision 14）

## 8. 验证

- [x] 8.1 后端：`cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 全量通过
- [x] 8.2 前端：`cd frontend && npx vitest run` 全量通过
- [x] 8.3 `cd backend && .venv/bin/python -m ruff check app/utils/mention_parser.py app/services/webhook_pipeline.py app/services/webhook_service.py app/api/endpoints/conversations.py app/schemas/conversation.py app/models/conversation.py consumer/webhook_agent_consumer.py` 无告警
