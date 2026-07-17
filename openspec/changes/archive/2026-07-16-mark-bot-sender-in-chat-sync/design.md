## Context

企微群聊采集链路 `scheduler/chat_sync/` 由四个职责清晰的模块组成：

- `decryptor.py` — `MessageDecryptor`：RSA + C-SDK 解密，`_format()` 把解密消息格式化为统一结构 `{msgid, from_user, msgtype, content, sdkfileid, msgtime}`。
- `fetcher.py` — `ChatFetcher`：编排拉取/解密/群验证/按日期分组；持有 `_target_userid`，当前**仅**用于 `_ensure_known_rooms` 筛选机器人所在的群。
- `persister.py` — `ChatPersister`：按 (collect_date, roomid) upsert 到 `chat_record_days.messages_json`（JSON 数组透传）。
- `sync_task.py` — `daily_chat_sync`：Asyncz 入口，从 `WEWORK_TARGET_USERID`（默认 `jiedanzhuli6`）注入 `_target_userid`。

约束（项目红线）：

- 不写兼容性代码（CLAUDE.md 规则 3）。
- 修改后端必须跑 `cd backend && .venv/bin/python3 -m pytest`。
- 后端代码规范遵循 `/Users/jiso/.claude/skills/python3-standards/SKILL.md`。

用户已拍板：标记放**消息级 JSON 字段**，字段名 `sender_type`，枚举 `"bot" | "user"`，**不做表结构迁移**。

## Goals / Non-Goals

**Goals:**

- 在采集阶段为每条落库消息打上 `sender_type`，使下游无需重复比对 userid 即可区分机器人/真实用户消息。
- 把 `_target_userid` 的语义从"仅群成员筛选"扩展为"同时作为单条消息发送者身份判定依据"。
- 保持改动面最小：不动表结构、不动 persister、不动查询接口契约。

**Non-Goals:**

- 不做表级统计列（如 `bot_message_count`）。
- 不做 alembic 迁移。
- 不改前端展示、不改查询 API 返回契约（`messages_json` 透传，新字段自动随 JSON 返回）。
- 不处理"机器人换了新账号"的历史回填——历史已落库消息的 `sender_type` 缺失，由下游按 `from_user == target_userid` 自行兼容（这是下游的职责，不在采集层本次范围）。
- 不重命名 `_target_userid` 或 `WEWORK_TARGET_USERID` 配置项。

## Decisions

### 决策 1：标记位置 = 消息级 JSON 字段，不改表结构

`chat_record_days.messages_json` 是 JSON 数组，每项是一条消息。新增 `sender_type` 写进每项对象，透传落库，无需 DDL。

**备选**：表级新增 `bot_message_count` 统计列——被否，因为下游（RAG 配对、纯客户消息过滤）需要**逐条**判定，统计列无法支撑。

### 决策 2：判定在 fetcher 层完成，而非 decryptor 层

`MessageDecryptor._format()` 是 `@staticmethod`，拿不到 `_target_userid`；且 decryptor 的职责是"解密 + 格式化"，发送者身份判定依赖业务配置（target_userid），属于编排层关注点。

**方案**：在 `ChatFetcher._group_by_date()` 中，对 `_format()` 产出的 `formatted` 字典补充 `sender_type` 字段——`fetcher` 已持有 `self._target_userid`，无需改 decryptor 构造签名，改动最内聚。

具体位置：`fetcher.py:261-264` 现有

```python
formatted = MessageDecryptor._format(msg)
if formatted:
    formatted["room_name"] = self._room_name_map.get(roomid, "")
    grouped[msg_date].append(formatted)
```

改为在补充 `room_name` 的同一处补充 `sender_type`。

**备选 A**：把 `_format` 改成实例方法、给 `MessageDecryptor` 注入 `target_userid`——被否，因为会让解密器耦合业务配置，且 `process_raw_items` 这条未被 fetcher 使用的旧路径也要跟着改，扩散面更大。

**备选 B**：在 persister 层标记——被否，persister 不该理解发送者语义，且 persister 拿不到 target_userid（需额外透传）。

### 决策 3：取值规则

- `from_user == _target_userid` → `"bot"`
- 其他所有情况（含 `from_user` 为空、为 None、为其他 userid）→ `"user"`

理由：`_target_userid` 是单值字符串配置，相等性判断最直接；空发送人归为 `"user"` 是保守默认（空 from 在企微会话存档里极少见，多为异常数据，不应误判为 bot）。

### 决策 4：不写兼容性代码

按 CLAUDE.md 规则 3，不为"历史已落库消息无 `sender_type`"做任何读取侧兼容。历史数据保持原样；下游消费时若读到缺字段，由下游自行处理。采集层只保证**新写入**的消息带 `sender_type`。

## Risks / Trade-offs

- **[历史数据无标记]** → 已落库的 `messages_json` 旧条目不含 `sender_type`。不回填、不兼容。下游需自行 `msg.get("sender_type", "user")` 兜底。本次明确不处理，记录在 Non-Goals。
- **[target_userid 切换账号]** → 若运营把 `WEWORK_TARGET_USERID` 换成新账号，切换后新采的消息按新账号判定 bot；切换前的历史消息仍按旧 from_user 落库（无 sender_type）。属预期行为，不在本次范围。
- **[空 from 归类]** → `from_user` 为空时归 `"user"`，极端情况下若企微把机器人消息的 from 留空会误判。企微会话存档的 from 字段对群消息必填，风险极低；如未来发现真实 case 再单独处理。
- **[JSON 字段冗余]** → 每条消息多一个 ~20 字节的字符串字段，单日单群消息量级（百~千条）下存储增量可忽略。

## Migration Plan

- 无 DDL、无数据迁移。
- 部署：合并改动后，下一次 `daily_chat_sync` cron（每日凌晨）自动写入带 `sender_type` 的新消息。
- 回滚：revert 代码即可；已写入的新消息多一个字段，查询侧透传 JSON 不受影响，无需清理。
- 验证：跑 `cd backend && .venv/bin/python3 -m pytest`；新增 `chat_sync` 单元测试覆盖 `sender_type` 判定。

## Open Questions

无。所有设计决策已与用户确认（标记层级=消息级 JSON、字段名=`sender_type` 枚举）。
