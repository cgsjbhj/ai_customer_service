## Context

`scheduler/chat_sync` 采集链路在 `SDKManager.decrypt_data` 中以 `json.loads(content.decode("utf-8"))` 解析 C-SDK `DecryptData` 返回的明文。企微会话存档 C-SDK 序列化用户文本时未按 RFC 8259 转义字符串内的控制字符（`U+0000`–`U+001F`），导致含真实换行/制表的聊天文本触发 `json.decoder.JSONDecodeError: Invalid control character`，被 `decrypt_raw_item` 的 `except Exception` 捕获后 `return None` 静默丢弃。动机见 `proposal.md - Why`。

现状代码定位：
- `backend/scheduler/chat_sync/sdk_wrapper.py:286`（`decrypt_data` 内 `json.loads`）——负载层，含用户文本，是触发点。
- `backend/scheduler/chat_sync/sdk_wrapper.py:248`（`get_chat_data` 内 `json.loads`）——信封层，含 seq/msgid/encrypt_chat_msg（base64），理论上不含控制字符。
- `backend/scheduler/chat_sync/decryptor.py` 全文日志用 `%s` 占位符，loguru 不插值，msgid/seq 以字面量 `%s` 输出。

## Goals / Non-Goals

**Goals:**
- 消除"含裸控制字符的真实消息被静默丢弃"这一数据丢失缺陷，恢复 `chat-record-sync`「全量采集」契约。
- 让排查日志能反映具体 msgid/seq，而非字面量 `%s`。

**Non-Goals:**
- 不回补历史已因该 bug 丢弃的消息（超出本次范围，且无可靠回溯手段）。
- 不重构 C-SDK 封装的整体结构，不替换 ctypes 调用方式。
- 不改 `messages_json` 的落库结构、不改任何 DB schema、不新增端点。

## Decisions

### Decision 1: 用 `json.loads(..., strict=False)` 而非自行清洗控制字符

**选择**：`json.loads(content.decode("utf-8"), strict=False)`。

**理由**：`strict=False` 是 CPython json 解析器内置的宽容模式，**精确放宽且仅放宽**"字符串值内未转义控制字符"这一条约束；JSON 的结构校验（括号配对、逗号、引号、键名、数值格式）仍按 strict 标准。这意味着：
- 对"结构损坏的真坏数据"仍会抛错并按既有 per-message 异常路径丢弃——不掩盖真正的数据损坏。
- 对"仅控制字符未转义的良好数据"放行——正是本 bug 的数据形态。

**备选 A：正则/手动把控制字符替换成转义序列后再 `json.loads`**。否决：JSON 解析的转义语义复杂（需正确处理 `\` 已是转义引导符的情况，避免把已转义的 `\n` 误处理成 `\\n`），手写清洗极易引入二次 bug，且重复造 CPython 已验证过的轮子。违反项目"禁止自己造轮子"红线。

**备选 B：在 `decrypt_raw_item` 的 except 里做 fallback 解析**。否决：把宽容解析放在 `sdk_wrapper`（数据产生层、单一 `json.loads` 点）比分散在调用方的 fallback 更内聚；且 fallback 模式会让正常路径与异常路径产生两份解析逻辑，增加维护负担。

### Decision 2: 信封层 `get_chat_data` 的 `json.loads` 一并改 `strict=False`

**选择**：同步改 `get_chat_data` 内的 `json.loads`。

**理由**：防御性一致。信封层当前不含用户文本，理论上不触发；但两处解析同一 C-SDK 输出流，统一策略避免未来若信封字段（如 msgid 拼接）引入控制字符时再次踩坑，且改动成本为零。

### Decision 3: 日志 `%s` → f-string，与项目规范对齐

**选择**：`decryptor.py` 全文 `logger.xxx("...%s", arg)` → `logger.xxx(f"...{arg}")`。

**理由**：`backend/CLAUDE.md` 明确"字符串格式化只能选择 f-format 或 join 拼接"。loguru 默认走 `str.format`，不处理 `%s`，导致 msgid/seq 永远输出为字面量 `%s`，排查时无法定位是哪条消息。这是纯可观测性改进，无行为变更。

**备选**：用 loguru 的 `.opt(colors=True).opt(record=True)` 机制。否决：过度工程，f-string 已满足需求且最贴合项目既有规范。

## Risks / Trade-offs

- **[控制字符原样进入 `messages_json` 及下游展示]** → 这是**期望行为**而非风险：消息正文本就含真实换行（用户输入），原样保留是其本来面貌；下游读取/前端展示本就应正确渲染换行符。若未来发现某消费方对裸 `\n` 处理不当，应在消费方修复，而非在采集层提前转换。
- **[`strict=False` 潜在掩盖真坏数据]** → 已在 Decision 1 评估：`strict=False` 只放宽控制字符约束，结构损坏仍抛错，不会掩盖。可接受。
- **[日志改动面]** → 仅 `decryptor.py` 单文件，5 处日志语句，改动机械且可肉眼核对，风险极低。

## Migration Plan

无数据迁移、无配置变更、无 API 契约变更。部署即生效：下一次 `daily_chat_sync` 定时触发时，含裸控制字符的消息将被正常采集。回滚策略：`git revert` 对应 commit 即可（改动集中在 2 个文件，无副作用残留）。
