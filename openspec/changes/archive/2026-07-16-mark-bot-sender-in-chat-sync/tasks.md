## 1. 核心实现

- [x] 1.1 在 `backend/scheduler/chat_sync/fetcher.py` 的 `_group_by_date()` 中，对 `MessageDecryptor._format(msg)` 产出的 `formatted` 字典补充 `sender_type` 字段：`from_user == self._target_userid` 时为 `"bot"`，否则为 `"user"`（含空/缺失 from_user）。在现有补充 `room_name` 的同一代码块（fetcher.py:261-264）内完成，保持内聚。
- [x] 1.2 确认 `from_user` 字段读取用 `formatted.get("from_user", "")`，避免 KeyError；空字符串与 `_target_userid` 比较自然落入 `"user"` 分支，无需额外判空分支（保持简洁，不写冗余兼容代码）。

## 2. 测试

- [x] 2.1 新增 `backend/tests/` 下 `chat_sync` 相关单元测试（若已存在测试文件则补充），覆盖 `ChatFetcher._group_by_date` 的 `sender_type` 判定：构造 `from_user == target_userid` 的消息 → 断言 `sender_type == "bot"`。
- [x] 2.2 测试用例：`from_user` 为其他 userid → 断言 `sender_type == "user"`。
- [x] 2.3 测试用例：`from_user` 为空字符串 / 缺失 → 断言 `sender_type == "user"`（保守默认，不得为 bot）。
- [x] 2.4 测试用例：roomid 不在 `_known_roomids` 或 msgtype 非允许类型 → 消息被丢弃，不进入结果、无 sender_type。
- [x] 2.5 测试用例：验证 `sender_type` 随 formatted 写入 grouped 结果，且 persister 透传后 `messages_json` 每项含该字段（可用 mock session 验证 upsert 收到的 messages 含 sender_type）。
- [x] 2.6 执行 `cd backend && .venv/bin/python3 -m pytest` 确保全量通过（含覆盖率 `--cov=app --cov-fail-under=40`）。

## 3. 代码质量

- [x] 3.1 执行 `cd backend && ruff format .` 格式化。
- [x] 3.2 执行 `cd backend && ruff check .` 静态检查，确保无错误无警告。
- [x] 3.3 按 `/Users/jiso/.claude/skills/python3-standards/SKILL.md` 复核新增代码：类型注解、命名、docstring 规范。

## 4. 验证收尾

- [x] 4.1 确认未触碰 `/frontend` 目录（后端改动隔离红线）。
- [x] 4.2 确认未新增 alembic 迁移、未改 `chat_record_days` 表结构、未改 `app/schemas/chat_record.py` 与 `app/api/endpoints/chat_record.py` 契约。
- [x] 4.3 `openspec status --change "mark-bot-sender-in-chat-sync"` 确认变更完整，准备 `/opsx:apply`。
