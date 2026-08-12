## Why

每日定时拉取聊天记录时，`scheduler/chat_sync` 链路对含**未转义控制字符**（真实换行 `\n`=0x0A、制表 `\t`=0x09 等）的明文消息 JSON 解析失败（`json.decoder.JSONDecodeError: Invalid control character`）。企微会话存档 C-SDK 的 `DecryptData` 返回的明文 JSON 未按 RFC 8259 转义字符串内的控制字符，而 `SDKManager.decrypt_data` 用默认 `strict=True` 的 `json.loads` 解析，导致整条消息被 `decrypt_raw_item` 捕获异常后 `return None` 静默丢弃——用户多行文本/粘贴内容成片丢失。这违反了 `chat-record-sync` 现有契约"全量群聊消息采集"中"存档范围内所有群聊 text/image 消息 SHALL 被采集"的承诺。

## What Changes

- `SDKManager.decrypt_data`（`scheduler/chat_sync/sdk_wrapper.py`）的明文 JSON 解析由 `json.loads(content.decode("utf-8"))` 改为 `json.loads(content.decode("utf-8"), strict=False)`，容忍 C-SDK 未转义的控制字符，使消息内容原样保留（含真实换行）。
- `SDKManager.get_chat_data` 同文件第 248 行的 `json.loads(...)` 一并改为 `strict=False`，保持信封层与负载层解析策略一致（信封理论上不含控制字符，改动仅为防御性一致）。
- `MessageDecryptor`（`scheduler/chat_sync/decryptor.py`）将全文日志的 `%s` 占位符改为 f-string，使排查时能看到具体 msgid/seq（当前 `logger.warning("...msgid=%s", ...)` 在 loguru 下不插值，`%s` 以字面量输出）。无行为变更，纯可观测性改进。

## Capabilities

### New Capabilities
<!-- 无新增 capability -->

### Modified Capabilities
- `chat-record-sync`: 扩展「全量群聊消息采集」requirement，补充"C-SDK 明文 JSON 含未转义控制字符时仍须成功解析并采集、不丢弃"的契约场景，收紧"静默丢消息"这一既有缺口。

## Impact

- **受影响代码**：`backend/scheduler/chat_sync/sdk_wrapper.py`（`decrypt_data`、`get_chat_data` 两个 `json.loads` 调用点）、`backend/scheduler/chat_sync/decryptor.py`（日志插值）。
- **受影响数据**：此前因裸控制字符被丢弃的消息（如 msgid `6878819118053500799_...`，发送者 `ChenJiaXuan`）修复后将正常落库；历史已丢失消息不在本次回补范围。
- **测试**：`decrypt_raw_item` 当前零覆盖（codegraph 确认），本次补充单元测试覆盖含裸控制字符的解密返回值。
- **无 API/DB schema/依赖变更**：不新增端点、不产生 alembic 迁移、不引入新依赖。`strict=False` 仅放宽"字符串内控制字符"一条，JSON 结构（括号/逗号/引号）仍严格校验。
