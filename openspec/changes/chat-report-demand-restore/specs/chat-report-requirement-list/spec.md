# Spec Delta

## MODIFIED Requirements

### Requirement: 需求清单生成替代诉求内容分析

需求分析清单 SHALL 与恢复的「诉求内容分析」栏目并存：报告生成管线同时产出需求清单（requirement）与诉求内容分析（demand）两个 LLM 维度，module-status 同时返回 requirement 与 demand 信号。数据库既有 demand 列 SHALL 继续保留并由恢复的生成链路重新写入。需求清单生成 SHALL 复用既有 LLM 开关与降级语义：LLM 关闭或调用失败时该栏目为空并展示空态，MUST NOT 影响其余栏目生成。

#### Scenario: 两栏目并存生成

- **WHEN** 变更上线后某日日报生成成功（LLM 开启）
- **THEN** 该报告 requirement 列与 demand 列均含 LLM 产出，module-status 同时返回 requirement 与 demand 信号

#### Scenario: 新报告无 demand 数据

- **WHEN** 变更上线后 LLM 开关关闭时段生成日报
- **THEN** 该报告 demand 列为空，module-status 不含 demand 信号，页面诉求内容分析栏目展示空态

#### Scenario: 历史报告仍可读

- **WHEN** 查看变更上线前生成的历史报告
- **THEN** 历史行数据可正常读取不报错，含 demand 数据的报告在恢复的诉求内容分析栏目可见

#### Scenario: LLM 关闭时空态

- **WHEN** LLM 开关关闭时段报告生成
- **THEN** 需求分析清单与诉求内容分析均为空并展示空态，其余统计栏目正常生成
