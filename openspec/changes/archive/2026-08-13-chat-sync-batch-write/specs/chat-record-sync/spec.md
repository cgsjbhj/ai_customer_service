## ADDED Requirements

### Requirement: 群聊消息分批入库

`daily_chat_sync` 采集链路 SHALL 在每批 SDK 拉取+解密+格式化完成后（每批约 500 条原始消息），立即将该批消息按 `(collect_date, roomid)` 分组持久化到 `chat_record_days`，而非在内存中积累全部消息后一次性写入。每批持久化 SHALL 使用独立的 DB 事务（短 session，用时借、不用即还）。

分批写入 SHALL 与全量一次性写入保持相同的最终结果：所有被采集的消息最终写入对应 (date, roomid) 记录中，消息顺序与字段结构不变。逐批写入依赖已实现的 `upsert` 合并语义（按 `msgid` 去重）与 `mark_collected` 增量累计语义，SHALL NOT 因分批而重复或丢失消息。

#### Scenario: 一批消息拉取后立即入库

- **GIVEN** 采集任务正在拉取多批 SDK 消息
- **WHEN** 完成一批 SDK 拉取+解密+格式化，产出该批按日期+群分组的消息
- **THEN** 系统立即将该批消息写入 `chat_record_days`（独立 DB 事务）
- **AND** 不等待其余批次全部拉取完成才落库

#### Scenario: 多批次写入后最终结果一致

- **GIVEN** 一个群聊在某日有 1200 条消息，分 3 个 SDK 批次拉取（每批约 500 条）
- **WHEN** 采集任务完成全部 3 批拉取并逐批入库
- **THEN** 该日该群的 `chat_record_days.messages_json` 包含全部 1200 条消息
- **AND** `message_count` 为 1200
- **AND** 消息按 msgtime 升序排列（与全量写入一致）

#### Scenario: 中间批次失败不影响已入库批次

- **GIVEN** 第 1 批已成功写入并 commit，第 2 批处理时 DB 连接断开
- **WHEN** 采集任务异常终止
- **THEN** 第 1 批的消息已持久化保留在 `chat_record_days` 中
- **AND** 下次采集任务重跑时，第 1 批消息不因重复采集而产生重复记录（`upsert` 按 msgid 去重合并）

#### Scenario: 无新消息时不产生任何批次

- **GIVEN** 起始 seq 之后无任何新消息
- **WHEN** 采集任务执行 `fetch_day`
- **THEN** 不 yield 任何批次，不触发任何 `persist_by_date` 调用
- **AND** 采集任务正常结束（不报错）

## MODIFIED Requirements

### Requirement: 采集目标日期包含启动当天

> 原 requirement 要求将启动当天纳入目标日期列表以捕获跨日边界消息。本 change 去除整个目标日期过滤机制（SDK 增量拉取到的消息按 msgtime 自然分天全部入库），本 requirement 由下方新 requirement 取代，原「构建目标日期列表」语义不再适用。

`daily_chat_sync` 采集链路 SHALL NOT 构建或维护「目标日期列表」。SDK 基于全局单调递增的 `last_seq` 游标增量拉取，拉到的消息天然只属于「上次游标之后」的新消息；其归属日历日期由 `msgtime`（东八区）自然决定。拉取到的**所有群聊消息**（解密后 `roomid` 非空、msgtype 在允许集合内）SHALL 全部入库，SHALL NOT 因不属于某预设日期集合而被 `not_in_target` 丢弃。跨日边界（启动当天凌晨）消息按 msgtime 归当天全部落库，不再依赖「把当天加入目标日期」的补丁。

`get_missing_dates`、`get_seq_before_date`、`_build_target_dates_async` SHALL 被删除（无有效调用）。

#### Scenario: SDK 增量拉取的所有群聊消息全部入库

- **GIVEN** 任务从 `last_seq` 增量拉取，拉到跨多日（昨天、今天凌晨）的群聊消息
- **WHEN** 消息经解密、格式化、按 msgtime 归日后分组
- **THEN** 所有群聊消息全部按各自 `msgtime` 归日入库，无任何消息因「不在目标日期」被丢弃
- **AND** 单聊消息（roomid 为空）仍被排除（由格式化必填校验）

#### Scenario: 跨日边界凌晨消息全部落库

- **GIVEN** 任务于 2026-08-13 01:00 启动，`last_seq` 已越过 2026-08-12 末尾、进入 2026-08-13 时段
- **WHEN** 拉取到 `msgtime` 落在 2026-08-13 00:00~01:00 的群聊消息
- **THEN** 该消息归入 `collect_date=2026-08-13` 并落库
- **AND** 不被任何日期过滤丢弃

#### Scenario: 不再构建目标日期列表

- **WHEN** 采集任务初始化阶段执行
- **THEN** 不查询、不构建目标日期列表，不调用 `get_missing_dates`、`get_seq_before_date`
- **AND** `_build_target_dates_async` 函数及上述 repository 方法被删除

## ADDED Requirements


