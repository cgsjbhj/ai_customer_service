# staff-group-reply-stats Specification（变更增量）

## MODIFIED Requirements

### Requirement: 发送消息总数统计

系统 SHALL 统计每个回复人在报告时段窗口内发送的员工消息总数（sender_type=2），与回复量（群）使用相同的时段口径；计数 MUST 包含被本时段配对事件计为有效回复、但消息时间落在时段窗口之外（窗口边界跨接）的回复消息，即同一报告内「回复量（群）≥ 1」的回复人 MUST NOT 出现「发送消息总数 = 0」。

#### Scenario: 时段窗口边界

- **WHEN** 员工 A 在时段窗口外发送消息、窗口内发送 5 条消息
- **THEN** 员工 A 的发送消息总数为 5

#### Scenario: 跨窗边界回复计入总数

- **WHEN** day 时段（09:00-18:30）报告将员工 A 于 19:10（evening 窗口）发出的回复计为有效回复事件
- **THEN** 该 day 时段报告中员工 A 的发送消息总数包含这条 19:10 的消息
