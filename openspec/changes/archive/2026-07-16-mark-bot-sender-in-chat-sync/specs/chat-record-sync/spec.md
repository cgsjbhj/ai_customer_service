## ADDED Requirements

### Requirement: 群聊消息发送者类型标记

`scheduler/chat_sync` 采集链路 SHALL 在每条落库的群聊消息对象中写入 `sender_type` 字段，取值为枚举字符串 `"bot"` 或 `"user"`。判定依据：该消息的 `from_user` 字段是否等于采集配置中的 `_target_userid`（环境变量 `WEWORK_TARGET_USERID`，默认 `jiedanzhuli6`）。

`sender_type` 判定规则（在 `ChatFetcher._group_by_date` 中、对 `MessageDecryptor._format()` 的输出补充该字段时执行）：

- `from_user == _target_userid` → `sender_type = "bot"`
- 其他所有情况（`from_user` 为其他 userid、为空字符串、缺失）→ `sender_type = "user"`

`sender_type` 写入消息级 JSON 对象，随 `chat_record_days.messages_json` 数组透传落库；不新增表列、不做数据库迁移。本要求不提供任何读取侧兼容逻辑（历史已落库消息不含 `sender_type`，由下游自行兜底）。

#### Scenario: 机器人账号发出的消息标记为 bot

- **WHEN** 一条解密后的群聊消息 `from_user == "jiedanzhuli6"`（即等于 `WEWORK_TARGET_USERID`）
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为 `"bot"`

#### Scenario: 非机器人账号发出的消息标记为 user

- **WHEN** 一条解密后的群聊消息 `from_user == "some_customer_001"`（不等于 `_target_userid`）
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为 `"user"`

#### Scenario: 发送人为空时保守归为 user

- **WHEN** 一条解密后的群聊消息 `from_user` 为空字符串或缺失
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为 `"user"`（不得为 `"bot"`）

#### Scenario: sender_type 随 messages_json 透传落库且不改表结构

- **WHEN** `ChatPersister.persist_by_date` 将按日期+群分组后的消息 upsert 到 `chat_record_days`
- **THEN** 每条消息对象的 `sender_type` 字段随 `messages_json` JSON 数组原样写入数据库
- **AND** `chat_record_days` 表不新增任何列、不产生 alembic 迁移文件

#### Scenario: 仅已知群且允许类型的消息才带 sender_type

- **WHEN** 一条消息的 roomid 不在 `_known_roomids`（机器人所在群）中，或 msgtype 不在 `ALLOWED_MSGTYPES`（text/image）中
- **THEN** 该消息在 `_group_by_date` 阶段被丢弃，不进入 `messages_json`，自然不产生 `sender_type` 标记
