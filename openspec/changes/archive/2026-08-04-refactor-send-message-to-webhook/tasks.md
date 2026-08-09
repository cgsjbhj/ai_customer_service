## 1. 配置与基础设施

- [x] 1.1 在 `app/core/config.py` 新增 `WEBHOOK_IP_WHITELIST: List[str]` 和 `WEBHOOK_ROBOT_CONFIG: dict` 配置项
- [x] 1.2 新建 `app/core/webhook_config.py` — robotKey 映射解析（robotKey → agent_id/send_source/adapter_config）
- [x] 1.3 在 `utils/constants.py` 新增 `WEBHOOK_TASK_STREAM` 常量
- [x] 1.4 在 `consumer/queue_names.py` 新增 `WEBHOOK_AGENT_TASK_QUEUE` 常量
- [x] 1.5 在 `.env.example` 添加 webhook 相关环境变量示例

## 2. 适配器层

- [x] 2.1 新建 `app/adapters/__init__.py` — 适配器注册与工厂函数
- [x] 2.2 新建 `app/adapters/base.py` — `BaseAdapter` 抽象基类（login / send_message）
- [x] 2.3 新建 `app/adapters/yjy_adapter.py` — 有机云适配器（login 鉴权 + token Redis 缓存 + send_message 文本/图片 + 401 重试 ≤3 次）

## 3. Schema 层

- [x] 3.1 新建 `app/schemas/webhook.py` — `WebhookRequest`（robotKey/conversationId/content/contentType/isGroupChat/type/pic/messageId/senderName 等字段）、`WebhookTaskPayload`（任务载荷）

## 4. 端点改造（send_message 双模式）

- [x] 4.1 新建 `app/services/webhook_service.py` — 会话映射刷新（Redis TTL=90s）、用户匹配（WecomExternalUser.name）、图片两段合并逻辑、webhook 任务构造与发布
- [x] 4.2 改造 `app/api/endpoints/conversations.py` 的 `send_message` — 双模式入口：robotKey 存在时走 IP 白名单 + webhook_service 流程；不存在时走现有 JWT 流程
- [x] 4.3 修改 `app/schemas/conversation.py` 的 `SendMessageRequest` — 新增 webhook 相关可选字段（robotKey/conversationId/contentType/isGroupChat/pic/messageId/senderName）

## 5. 消费者

- [x] 5.1 新建 `consumer/webhook_agent_consumer.py` — `WebhookAgentConsumer`：JSON 解包 → call_agent() → 适配器回发 → PG 写入（含图片 COS 上传+file_record 登记）
- [x] 5.2 修改 `consumer/main.py` — 注册 `WebhookAgentConsumer` 到 BrokerAdapter
- [x] 5.3 修改 `consumer/redis_streams_adapter.py` 的拓扑映射 — 新增 `webhook_task_stream` → Redis Stream 订阅

## 6. 测试

- [x] 6.1 新增 `tests/unit/test_webhook_auth.py` — IP 白名单校验、robotKey 映射、用户匹配单元测试
- [x] 6.2 新增 `tests/unit/test_yjy_adapter.py` — 登录、token 缓存、发送、401 重试单元测试
- [x] 6.3 新增 `tests/unit/test_webhook_image_merge.py` — 图片两段缓存合并单元测试
- [x] 6.4 新增 `tests/integration/test_webhook_api.py` — send_message webhook 模式端到端集成测试
- [x] 6.5 新增 `tests/unit/test_webhook_agent_consumer.py` — 消费者逻辑单元测试
- [x] 6.6 运行全量后端测试确保无回归：`cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70`
