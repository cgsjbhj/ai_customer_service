## Why

企微群聊采集链路（`scheduler/chat_sync`）已能拉取、解密、过滤并按"天+群"维度持久化群聊消息，但落库的每条消息**只有 `from_user` 原始发送人 userid，没有"这条消息是否来自机器人账号"的语义标记**。

`_target_userid`（当前值 `jiedanzhuli6`）目前仅在 `_ensure_known_rooms` 中用于**筛选机器人所在的群**，未在单条消息层面识别发送者身份。下游（RAG 知识库构建、运营查询、问答对抽取）无法直接区分一条群聊消息是机器人回复还是真实客户发言，导致无法构建 `客户提问 → 机器人回答` 的配对，也难以过滤出"纯客户消息"。

本次变更在采集阶段就为每条消息打上发送者类型标记，把发送者身份识别下沉到数据源头，避免下游每消费一次都要重复比对 userid。

## What Changes

- 在采集链路中，用 `_target_userid` 对每条解密消息的 `from_user` 做相等性判断，识别该消息是否由机器人账号发出。
- 在 `MessageDecryptor._format()` 输出的统一消息结构中**新增 `sender_type` 字段**，取值枚举 `"bot" | "user"`：
  - `from_user == _target_userid` → `"bot"`
  - 否则 → `"user"`
- 标记写在消息级 JSON 对象里，落库进 `chat_record_days.messages_json` 数组的每一项；**不新增表列、不做 alembic 迁移**（按用户决策：消息级 JSON 字段）。
- 将 `_target_userid` 的可见性从"仅用于群筛选"扩展到"同时用于消息级发送者判定"。

**不在本次范围**：不改动表结构、不新增统计列、不改前端展示、不改查询接口返回契约（查询接口本就透传 `messages_json`，新字段自动随 JSON 返回）。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-record-sync`：采集后落库的消息结构新增 `sender_type` 字段；`_target_userid` 的语义从"仅群成员筛选"扩展为"同时作为单条消息发送者身份判定依据"。

> 注：`openspec/specs/` 当前未含 `chat-record-sync` 的 spec 目录（历史 change 尚未落地 spec 文件）。本次在 specs 阶段将新建 `specs/chat-record-sync/spec.md`，覆盖该能力的完整契约（含新增的发送者类型标记要求）。

## Impact

### 后端

- **修改**：`scheduler/chat_sync/decryptor.py` — `MessageDecryptor._format()` 输出新增 `sender_type` 字段；判定逻辑需要拿到 `_target_userid`。
- **修改**：`scheduler/chat_sync/fetcher.py` — `_group_by_date()` 调用 `_format()` 时需把 `_target_userid` 传入（或在 fetcher 层补充标记）。
- **不改**：`scheduler/chat_sync/persister.py` — 透传 `messages_json`，新字段自动随 JSON 写入，无需改动。
- **不改**：`app/models/chat_record.py` / alembic 迁移 — 不动表结构。
- **不改**：`app/api/endpoints/chat_record.py` / `app/schemas/chat_record.py` — 查询透传 JSON，契约不破坏。

### 测试

- 新增/补充 `scheduler/chat_sync` 的单元测试：验证 `from_user == target_userid` 时 `sender_type == "bot"`，否则 `"user"`；验证 `from_user` 为空时归为 `"user"`。

### 依赖与系统

- 无新增依赖；无数据库迁移；无配置项变更（复用既有 `WEWORK_TARGET_USERID`）。
