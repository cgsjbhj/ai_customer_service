## ADDED Requirements

### Requirement: 采集目标日期包含启动当天

`daily_chat_sync` SHALL 将启动当天（`today`）纳入采集目标日期，与"前一天"及补拉窗口（`today-5` 至 `today-2`）的缺失日期一同作为拉取过滤目标。跨日边界（启动当天凌晨 00:00 至任务启动时刻）产生的群聊消息 SHALL 被采集并落库，SHALL NOT 因不属于"前一天"而被 `not_in_target` 丢弃。

#### Scenario: 启动当天凌晨消息被采集

- **GIVEN** 任务于 2026-08-12 01:00 启动，起始 `seq` 已越过 2026-08-11 末尾、进入 2026-08-12 时段
- **WHEN** 拉取到 `msgtime` 落在 2026-08-12 00:00~01:00 的群聊消息
- **THEN** 该消息被归入 `collect_date=2026-08-12` 并落库
- **AND** 不因"目标日期仅含前一天"而被丢弃

#### Scenario: 目标日期去重且包含启动当天

- **GIVEN** 任务启动当天为 D
- **WHEN** 构建目标日期列表
- **THEN** 列表包含 D、D-1，以及补拉窗口（D-5 至 D-2）内未完整采集的日期
- **AND** 各日期不重复出现

### Requirement: 同日期同群聊消息合并写入

`ChatRecordRepository.upsert` SHALL 在目标 `(collect_date, roomid)` 已有记录时，将新消息**按 `msgid` 去重合并**到已有 `messages_json` 数组（后到的同 `msgid` 消息覆盖先到的），并将 `message_count` 更新为合并后的实际消息数。SHALL NOT 用新消息数组全量替换已有 `messages_json`。

#### Scenario: 已有记录时合并新增消息

- **GIVEN** `chat_record_days` 中 `(collect_date=2026-08-12, roomid=wr_A)` 已有 100 条消息
- **WHEN** 同一日期同一群聊的新一批 50 条消息（`msgid` 均不与已有重复）被 upsert
- **THEN** 该记录 `messages_json` 更新为 150 条（100 已有 + 50 新增）
- **AND** `message_count` 更新为 150

#### Scenario: 同 msgid 消息去重

- **GIVEN** `chat_record_days` 中已有消息包含 `msgid=msg_001`
- **WHEN** 新一批消息中也包含 `msgid=msg_001`
- **THEN** `messages_json` 中仅保留一条 `msgid=msg_001`，内容为新一批的版本
- **AND** `message_count` 不因该重复消息增加

#### Scenario: 新群聊首次写入行为不变

- **GIVEN** `chat_record_days` 中不存在 `(collect_date, roomid)` 的记录
- **WHEN** 一批消息被 upsert 到该 (date, roomid)
- **THEN** 系统新建一行，`messages_json` 为该批全部消息，`message_count` 为该批消息数

### Requirement: 采集进度 partial/success 状态机

`CollectionTracker.status` SHALL 支持 `partial`（当天仅采到部分）与 `success`（完整采完）两种取值。启动当天采集完成时 SHALL 标记为 `partial`；该日期在次日作为"前一天"被重采后 SHALL 翻转为 `success`。`get_missing_dates` SHALL 将补拉窗口内 `status != success` 的日期视为缺失并纳入补拉。`mark_collected` 对已存在的 tracker 记录 SHALL 累加 `message_count`、`last_seq` 取较大值，而非覆盖，以支持同一天多次采集。

#### Scenario: 启动当天采集成 partial

- **GIVEN** 任务于 2026-08-12 01:00 启动，采到 2026-08-12 凌晨消息
- **WHEN** 该日期持久化完成
- **THEN** `collection_tracker` 中 `collect_date=2026-08-12` 的记录 `status=partial`

#### Scenario: 次日重采翻转 success

- **GIVEN** `collection_tracker` 中 `collect_date=2026-08-12` 记录 `status=partial`
- **WHEN** 2026-08-13 01:00 任务将 2026-08-12 作为"前一天"重采并持久化
- **THEN** 该记录 `status` 翻转为 `success`，`messages_json` 合并为完整一天（凌晨段 + 白天段）

#### Scenario: partial 日期视为缺失纳入补拉

- **GIVEN** 2026-08-13 任务失败，`collect_date=2026-08-12` 记录停留在 `status=partial`
- **WHEN** 2026-08-14 任务构建补拉窗口（D-5 至 D-2，含 2026-08-12）并查询缺失日期
- **THEN** 2026-08-12 因 `status != success` 被判定为缺失，纳入目标日期补拉

#### Scenario: message_count 累加、last_seq 取较大值

- **GIVEN** `collection_tracker` 已有 `(collect_date=2026-08-12, status=partial, message_count=30, last_seq=1500)` 的记录
- **WHEN** 同日期第二批消息（80 条，最大 seq=2000）采集完成并 `mark_collected`
- **THEN** 记录更新为 `message_count=110`（累加）、`last_seq=2000`（取较大值）

### Requirement: 消息时间按东八区归日

采集链路将消息 `msgtime`（毫秒时间戳）转换为日历日期以决定其归属 `collect_date` 时，SHALL 使用东八区（UTC+8）时区，SHALL NOT 依赖服务器/容器的本地时区。

#### Scenario: UTC 服务器下东八区凌晨消息归日正确

- **GIVEN** 服务器/容器运行在 UTC 时区
- **WHEN** 一条 `msgtime` 对应东八区 2026-08-12 00:30 的群聊消息被处理
- **THEN** 该消息被归入 `collect_date=2026-08-12`，而非 2026-08-11
