# staff-timeliness-extra-metrics Specification

## Purpose

员工时效记录补充「回复量」「发送消息量」两个派生字段，并调整前端员工时效表的列展示。

## Requirements

### Requirement: 回复量字段

`aggregate_staff_timeliness` 返回的每条员工与未匹配回复人记录 SHALL 包含 `reply_count` 字段，取值为该记录 5 个已回复分桶计数之和（`under_1 + 1_5 + 5_15 + 15_30 + over_30`），不含 `unanswered`。

#### Scenario: 员工回复量求和

- **WHEN** 某员工 buckets 为 `{under_1: 3, 1_5: 5, 5_15: 2, 15_30: 1, over_30: 0, unanswered: 0}`
- **THEN** 该员工 `reply_count = 11`

#### Scenario: 未匹配回复人同样有回复量

- **WHEN** 一条未匹配回复人记录（无 staff_id）有回复分桶计数
- **THEN** 该记录 `reply_count` 同样按 5 个已回复分桶求和

### Requirement: 发送消息量字段

`process_slot` 在拿到 staff_timeliness 结果后 SHALL 用已加载的 `groups_raw` 构建 `wx_user_id → 当前时段窗口内 sender_type=2 消息数` 映射，并按 `responder_wx_user_id` 回填 `message_count` 到每条员工与未匹配回复人记录。时段窗口为 `[slot_start_ms, slot_end_ms]`。`responder_wx_user_id` 为空或该用户在时段内无消息时 `message_count = 0`。MUST NOT 额外查询数据库。

#### Scenario: 时段内消息计数

- **WHEN** 员工 wx_user_id="wx_a"，当前时段 day 内该 userid 在 groups_raw 中有 12 条 sender_type=2 消息
- **THEN** 该员工 `message_count = 12`

#### Scenario: 时段外消息不计

- **WHEN** 员工 wx_a 在当日 22:00 发了消息，但当前时段是 day（09:00-18:30）
- **THEN** 该员工 `message_count` 不含这条 22:00 消息

#### Scenario: 缺失 wx_user_id

- **WHEN** 某记录 `responder_wx_user_id` 为 None
- **THEN** 该记录 `message_count = 0`

### Requirement: 前端表展示

前端「二、员工时效分布（按部门）」表的列 SHALL 调整为：员工/回复人 + 5 个已回复分桶（under_1/1_5/5_15/15_30/over_30）+ 回复量 + 发送消息量。MUST 移除 `unanswered` 列；MUST NOT 影响一览图 KPI 的未回复数与覆盖对账展示。旧报告无 `reply_count`/`message_count` 时列 fallback 显示 0。

#### Scenario: 列调整

- **WHEN** 渲染员工时效表
- **THEN** 表头不含「未回复」列，含「回复量」「发送消息量」两列

#### Scenario: 历史报告兼容

- **WHEN** 加载本变更前生成的报告（记录无 reply_count/message_count）
- **THEN** 回复量、发送消息量列显示 0，页面无报错
