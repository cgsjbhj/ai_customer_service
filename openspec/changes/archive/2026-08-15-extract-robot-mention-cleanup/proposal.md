## Why

有机云群聊中用户 `@机器人名` 提问时，webhook 推送的 `content` 会带 `@机器人名` 前缀，当前该原始文本被原样交给 agent，导致 agent 收到的提问混着 @ 提及、影响语义理解与知识库检索。需要在 webhook 入口剥离 `@机器人名` 前缀。同时，`conversations.py` 中存在无调用方的死代码（`_call_agent`、`create_conversation`），需一并清理。

## What Changes

- 新增 `MentionParser` 消息内容解析类，剥离群聊消息开头的 `@机器人名` 前缀（兼容「`@名 内容`」带空格与「`@名内容`」不带空格两种格式）。
- `WEBHOOK_ROBOT_CONFIG` 每个 robotKey 项新增 `robot_name` 字段（剥离匹配的机器人名来源）与 `client` 字段（消息来源标记，如 `yjy_wework`）。
- webhook 发布任务时携带 `client`，消费者落库时写入会话 `Conversation.client` 列（新增列 + Alembic 迁移）。
- 建立 `WebhookPipeline` 责任链（`StageResult`/`WebhookContext`/`WebhookStage`/`WebhookPipeline`），把 webhook 入口的「消息内容处理」段抽象为有序 stage 链（本 change 建 `ImageMergeStage → MentionStripStage → PublishStage`），作为后续 webhook-message-filter / image-text-pairing 挂载 stage 的共享基础。
- `send_message` webhook 模式（`req.robotKey` 存在）经 `MentionStripStage` 在发布任务前对群聊消息剥离 `@机器人名`；剥离后为空则短路不发任务。
- 删除死代码：后端 `_call_agent`（0 调用方）、`create_conversation` 端点 + `CreateConversationRequest` schema、前端 `createConversation` 封装（均无生产调用方，前端「新建会话」走 WS 懒持久化；测试 fixture 同步迁移）。

## Capabilities

### New Capabilities
- `robot-mention-parse`: 群聊消息中 `@机器人名` 的识别与剥离规则（`MentionParser` 的行为契约）。

### Modified Capabilities
- `send-message-webhook`: webhook 模式新增「发布任务前剥离 `@机器人名`」步骤，及「任务携带 `client` 来源标记并落库」。

## Impact

- 后端新增：`app/utils/mention_parser.py`、`app/services/webhook_pipeline.py`、`tests/unit/test_mention_parser.py`、`tests/unit/test_webhook_pipeline.py`
- 后端修改：`app/core/config.py`（`WEBHOOK_ROBOT_CONFIG` 加 `robot_name`/`client`）、`app/services/webhook_service.py`（`handle_image_merge`/`publish_task` 拆为 stage + `publish_task` 传 `client`）、`app/api/endpoints/conversations.py`（接入 pipeline + 传 `client` + 删 `_call_agent`/`create_conversation`）、`app/schemas/conversation.py`（删 `CreateConversationRequest`）、`app/schemas/webhook.py`（`WebhookTaskPayload` 加 `client`）、`app/models/conversation.py`（`Conversation` 加 `client` 列）+ Alembic migration、`consumer/webhook_agent_consumer.py`（落库写 `client`）、`tests/integration/test_conversations.py`（fixture 迁移）、`tests/integration/test_webhook_api.py`（补剥离集成测试）
- 前端修改：`frontend/src/api/modules/conversation.ts`（删 `createConversation`）
- 无新增依赖；新增 1 个数据库迁移（`conversations` 加 `client` 列）。
