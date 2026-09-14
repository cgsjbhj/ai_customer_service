# redis-stream-lifecycle Specification

## Purpose
Redis Stream 条目生命周期管理：为全部任务流（task/persist/knowledge_import/webhook）的发布与消费定义容量上限与删除契约，防止 stream 条目与 PEL 只增不减导致 Redis 内存无界增长，并在故障期（指数级入队）提供硬上限保护。

## Requirements
### Requirement: 发布侧 maxlen 上限
所有任务流的生产者发布消息时 SHALL 携带近似修剪上限 `MAXLEN ~ 50000`，使单个 stream 的条目数不超过该上限（超出时最老条目被挤掉）。

#### Scenario: 常规发布
- **WHEN** 生产者向任一任务流发布消息
- **THEN** 该 stream 条目数不超过 50000（近似值），无需人工修剪

#### Scenario: 故障期指数入队
- **WHEN** 入队速率远超消费速率（如回声循环）
- **THEN** stream 条目数仍被钉死在 50000 上限内，Redis 内存不随故障时长无界增长

### Requirement: 消费完成即删除条目
消费者处理一条消息并得到终态结果（SUCCESS 或 DROP）后，SHALL 对该 stream 条目执行 XDEL 删除；结果为 RETRY 时 MUST NOT 删除（保留给未来重投机制）。

#### Scenario: 消费成功后删除
- **WHEN** 一条消息被消费者成功处理（SUCCESS）
- **THEN** 该消息的 stream 条目被删除，stream 不保留已消费历史

#### Scenario: 永久失败丢弃后删除
- **WHEN** 一条消息被消费者按永久失败丢弃（DROP）
- **THEN** 该消息的 stream 条目同样被删除

#### Scenario: 待重试消息保留
- **WHEN** 一条消息的处理结果为 RETRY
- **THEN** 该消息的 stream 条目保留（等待未来重投机制或启动清理）
