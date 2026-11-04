# Spec Delta

## MODIFIED Requirements

### Requirement: 超时为纯等待时长单一口径

系统 SHALL 以「客户发送 → 首条我方侧回复」的纯等待时长（`reply_duration_seconds`）作为时效唯一评价，我方侧回复 = 机器人或**任一员工**（不再要求属于该群绑定并集）；MUST NOT 再以多级分桶（under_1/1_5/5_15/15_30/over_30）作为评价依据。`bucket` 列降级为遗留字段，新评价与聚合 MUST NOT 依赖它。首条我方侧回复来自非绑定员工（替回）的回合按「替回回合不纳入统计」处理。

#### Scenario: 等待时长按时间差计算

- **WHEN** 客户于 16:06:38 发送消息，任一我方员工（不限于绑定负责人）于 16:10:38 回复
- **THEN** 该回合等待时长为 240 秒（4 分钟），记录于 `reply_duration_seconds`

## ADDED Requirements

### Requirement: 替回回合不纳入统计

首条我方侧回复来自非绑定员工（替回）的回合 SHALL 整体不纳入时效与超时统计：MUST NOT 落配对事件（无 `reply_duration_seconds`/`is_timeout`），MUST NOT 计入一览 KPI、超时会话清单与员工时效双轨，SHALL NOT 归因到替回人或绑定人任何一方。绑定员工或机器人回复的回合统计口径不变；未绑定群维持现行处理。

#### Scenario: 替回回合剔除

- **WHEN** 某绑定群（绑定人 A）客户提问后，非绑定员工 B 于 10 分钟时回复
- **THEN** 该回合不产生配对事件，KPI、超时会话清单与员工时效均不含该回合，A 与 B 的指标均不变

#### Scenario: 先超时后替回的报表重算

- **WHEN** 某回合先超时提醒，随后非绑定员工回复，报告按新口径重跑
- **THEN** 该回合不再出现在超时清单与 KPI 计数中（提醒侧记录同步移除，见 reply-timeout-reminder）

#### Scenario: 绑定人回复照旧

- **WHEN** 绑定群内绑定员工回复客户提问
- **THEN** 照旧产生配对事件，时长与超时按现行口径判定并归因实际回复人

#### Scenario: 机器人回复照旧

- **WHEN** 回合的首条我方侧回复来自机器人
- **THEN** 照旧视为有效回复，计入机器人回复数，不影响个人时效指标
