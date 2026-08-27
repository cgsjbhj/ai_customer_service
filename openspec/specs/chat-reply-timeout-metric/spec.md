# chat-reply-timeout-metric Specification

## Purpose
回复超时以纯等待时长为单一口径：员工时效、一览图 KPI 与超时会话清单统一采用时长统计。

## Requirements
### Requirement: 超时为纯等待时长单一口径

系统 SHALL 以「客户发送 → 负责人首回复」的纯等待时长（`reply_duration_seconds`）作为时效唯一评价，MUST NOT 再以多级分桶（under_1/1_5/5_15/15_30/over_30）作为评价依据。`bucket` 列降级为遗留字段，新评价与聚合 MUST NOT 依赖它。

#### Scenario: 等待时长按时间差计算

- **WHEN** 客户于 16:06:38 发送消息，负责人于 16:10:38 回复
- **THEN** 该回合等待时长为 240 秒（4 分钟），记录于 `reply_duration_seconds`

### Requirement: 单一超时阈值

系统 SHALL 以单一可配置阈值（`CHAT_ANALYSIS_TIMEOUT_SECONDS`，默认 900）判定超时：`is_timeout = reply_duration_seconds IS NOT NULL AND reply_duration_seconds >= 阈值`。事件落库 MUST 回填 `is_timeout`；所有超时统计与会话清单 MUST 委托该口径，MUST NOT 存在第二种超时判定。

#### Scenario: 阈值边界

- **WHEN** 阈值为 900 秒，一条回合等待 899 秒、另一条等待 900 秒
- **THEN** 前者 `is_timeout=FALSE`，后者 `is_timeout=TRUE`

### Requirement: 员工时效为时长统计

员工时效 SHALL 以连续时长指标呈现：平均等待、中位数等待、P90 等待（秒）、超时数、超时率（超时数/已回复数）、未回复数；MUST NOT 以分桶计数作为主指标。

#### Scenario: 时长统计聚合

- **WHEN** 员工 A 在该时段有 5 条已回复回合，等待时长分别为 60/120/300/960/1800 秒，阈值 900
- **THEN** A 的超时数=2（960、1800）、超时率=40%，且返回其平均/中位数/P90 等待时长

### Requirement: 一览图 KPI 采用时长口径

overview KPI SHALL 返回平均回复时长、超时数、超时率与未回复数，MUST NOT 返回 6 分桶分布。

#### Scenario: 一览图不含分桶

- **WHEN** 查询某报告 overview
- **THEN** 响应含 avg_reply_seconds、timeout_count、timeout_rate、unanswered_count，不含 buckets 分桶对象

### Requirement: 超时会话清单基于时长阈值

超时会话清单 SHALL 以 `is_timeout=TRUE OR 回复消息为空（未回复）` 为过滤，MUST NOT 以分桶名过滤；清单与导出 MUST 展示等待时长与是否超时。

#### Scenario: 按时长阈值过滤清单

- **WHEN** 查询超时会话清单（阈值 900）
- **THEN** 返回所有 `is_timeout=TRUE` 的已回复回合与全部未回复回合，每条含 reply_duration_seconds 与 is_timeout
