# chat-incremental-stream Specification

## Purpose
采集侧将每轮增量拉取到的新消息以事件形式发布到 Redis Stream，消费侧以消费者组订阅，为后续准实时消息处理（如超回复时效提醒）提供与采集进程解耦、可重投、可独立扩展的事件通道。

## Requirements

### Requirement: 增量消息事件发布

采集任务在每批消息成功持久化到 `chat_record_days` 后，SHALL 将该批新消息按 `(collect_date, roomid)` 粒度发布到增量消息流（Redis Stream）：每个「日期 + 群」组合一条事件，载荷 SHALL 包含 `collect_date`、`roomid`、`room_name`、`messages`（该群本批全部格式化消息项，沿用既有消息字段结构，含 `msgid`/`sender_type`/`msgtime`）、`last_seq`（发布时的采集游标）。本批无消息时 SHALL NOT 发布任何事件。发布 SHALL 携带近似修剪上限（MAXLEN ~ 50000），遵循 `redis-stream-lifecycle` 能力的容量与删除契约。

#### Scenario: 持久化成功后按群发布

- **WHEN** 一轮增量采集将 3 个群的新消息持久化成功
- **THEN** 增量消息流新增 3 条事件，每条事件的 `messages` 仅含该群本批新消息
- **AND** 每条事件载荷含 `collect_date`/`roomid`/`room_name`/`messages`/`last_seq`

#### Scenario: 无新消息不发布

- **WHEN** 一轮增量采集拉取到 0 条新消息
- **THEN** 增量消息流不新增任何事件

#### Scenario: 发布携带容量上限

- **WHEN** 发布事件到增量消息流
- **THEN** 发布命令携带近似 MAXLEN ~ 50000 修剪参数，流条目数有界

### Requirement: 发布失败不阻断采集

事件发布失败（Redis 不可用、写入异常）SHALL NOT 使采集任务失败或回滚已持久化的消息；采集任务 SHALL 记录发布失败日志并继续处理后续批次。消息以 `chat_record_days` 为唯一存储，事件仅服务于准实时处理；消费方 SHALL 可容忍事件缺口（缺口消息仍可从存储读取）。

#### Scenario: Redis 异常时采集继续

- **WHEN** 某批消息已持久化，但向增量消息流发布事件时 Redis 连接异常
- **THEN** 该批消息仍完整保留在 `chat_record_days` 中
- **AND** 采集任务不中断，继续拉取并持久化后续批次
- **AND** 日志记录该次发布失败

### Requirement: 至少一次投递与消费幂等

增量消息流 SHALL 以消费者组（consumer group）方式消费，提供至少一次（at-least-once）投递语义：消费者处理成功（SUCCESS）或按永久失败丢弃（DROP）后删除流条目（XDEL）；瞬时失败（RETRY）不删除条目、保留重投。事件载荷中的 `msgid` SHALL 可作为消费方去重键，同一事件重复投递不产生重复副作用。

#### Scenario: 处理成功后条目删除

- **WHEN** 占位消费者成功处理一条增量事件
- **THEN** 该流条目被删除，消费者组 pending 列表不残留

#### Scenario: 重复投递不产生副作用

- **WHEN** 同一事件因重投被占位消费者处理两次
- **THEN** 两次消费结果均为成功，无错误、无重复副作用

### Requirement: 占位消费者行为

系统 SHALL 在既有消费者进程内提供增量消息流的占位消费者：解析事件载荷，输出结构化日志（含群标识、日期、消息条数、采集游标），消费结果为成功；占位消费者 SHALL NOT 修改任何业务数据。后续消息处理器（如超回复时效提醒）SHALL 可在该消费者内扩展，无需改动采集侧。

#### Scenario: 占位消费输出结构化日志

- **WHEN** 占位消费者收到一条含 12 条消息的（日期, 群）事件
- **THEN** 日志记录该事件处理摘要（群、日期、消息条数、last_seq）
- **AND** 消费结果为 SUCCESS，无业务数据变更

#### Scenario: 载荷损坏按永久失败丢弃

- **WHEN** 事件载荷无法解析为合法事件结构（如 JSON 损坏、必填字段缺失）
- **THEN** 消费者按永久失败丢弃该事件（DROP）并记录告警日志
