## 1. 失败测试（RED）

- [x] 1.1 在 `backend/tests/unit/` 新建（或复用 `test_decryptor_format.py`）测试，构造一个 C-SDK 解密返回的明文 JSON，其 `text.content` 内嵌**裸控制字符**（真实换行 `\n`=0x0A、制表 `\t`=0x09），调用 `MessageDecryptor.decrypt_raw_item`，断言返回的 dict 非空且 `content` 原样保留控制字符。
- [x] 1.2 运行该测试，确认当前因 `json.loads(strict=True)` 抛 `JSONDecodeError` 而返回 `None`（测试失败），失败原因正是预期中的"控制字符未转义"。

## 2. 主修复（GREEN）

- [x] 2.1 修改 `backend/scheduler/chat_sync/sdk_wrapper.py` 的 `decrypt_data`：`json.loads(content.decode("utf-8"))` → `json.loads(content.decode("utf-8"), strict=False)`。
- [x] 2.2 同文件 `get_chat_data` 的 `json.loads(content.decode("utf-8"))` 一并改 `strict=False`（信封层防御性一致）。
- [x] 2.3 重跑 1.1 的测试，确认转绿（消息不再被丢弃，控制字符原样保留）。

## 3. 日志插值清理

- [x] 3.1 修改 `backend/scheduler/chat_sync/decryptor.py` 全文 `logger.xxx("...%s", arg)` 为 f-string（55/62/65/74/78 行等所有占位点），确保 msgid/seq 实际插值。
- [x] 3.2 确认改动无行为变更，仅可观测性改进。

## 4. 验证

- [x] 4.1 运行后端全量测试：`cd backend && .venv/bin/python3 -m pytest`，确认全部通过、无新增失败、无 warning 以外异常。
- [x] 4.2 运行 `ruff format .` 与 `ruff check .`（在 `backend/` 下），确认无错误无警告。
