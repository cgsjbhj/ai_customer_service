## 1. 图片占位过滤修复

- [x] 1.1 `app/services/webhook_pipeline.py` 的 `ImageMergeStage`：第一阶段判定从 `request.pic` 改为 `request.contentType == 7`，缓存后返回 SHORT_CIRCUIT 短路（不再发布占位任务）
- [x] 1.2 更新 `tests/unit/test_webhook_image_merge.py`：新增「chat.message + contentType=7 且 pic 空 → 缓存并返回 None」场景

## 2. 事件类型白名单准入

- [x] 2.1 `app/api/endpoints/conversations.py` 增加模块级常量 `_WEBHOOK_ALLOWED_TYPES = frozenset({"chat.message"})`，并在 `_send_message_webhook` 回声拒收之后、IP 解析之前挂载白名单过滤：非白名单 `type` 记 warning（含 type/robotKey/messageId）并返回 `success(_empty_pair())`
- [x] 2.2 新增单测（`tests/unit/` 或扩展 `test_webhook_pipeline.py`）：robot.login（无 conversationId）拒收且不建会话映射不发布任务 / chat.message 正常进入处理链 / message.image 拒收 / 拒收响应为 200 空 pair

## 3. 验证

- [x] 3.1 后端：`cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 全量通过
- [x] 3.2 `cd backend && .venv/bin/python -m ruff check` 无告警

## 4. 消息形态白名单准入（contentType，2026-09-16 追加）

- [x] 4.1 `app/api/endpoints/conversations.py` 增加模块级常量 `_WEBHOOK_ALLOWED_CONTENT_TYPES = frozenset({1, 7})`，并在 `_send_message_webhook` 事件类型白名单之后、IP 解析之前挂载形态过滤：非白名单 `contentType`（含 1011 系统通知，缺省兜底 1）记 warning（含 contentType/robotKey/messageId/content 片段）并返回 `success(_empty_pair())`
- [x] 4.2 扩展 `tests/unit/test_webhook_pipeline.py` 新增 `TestContentTypeWhitelist`：1011 系统通知拒收且不建会话映射不发布任务 / 未知 contentType 拒收 / contentType=1 放行 / contentType=7 放行 / 缺省 contentType 兜底放行
- [x] 4.3 重跑 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70`（1048 passed, 84.73%）与 `ruff format`/`ruff check` 全部通过
- [x] 4.4 存量清理：移除 IP 白名单注释化后遗留的未使用 `settings` import（F401）及 `test_webhook_pipeline.py` 中 11 处死 patch（`conv_mod.settings.WEBHOOK_IP_WHITELIST`）

<!-- 2026-09-16 用户决策：非客户过滤（原组1表结构/组3/组4 test-chat/组5 TTL）整体移出本 change，已实现部分已回滚，如后续需要另开 change。 -->
