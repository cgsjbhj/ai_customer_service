# Proposal

## Why

现行超时口径只认**绑定负责人**的回复为有效回复：绑定人缺位、其他员工替回时，回合仍被视为未回复——未回复数与超时率虚高、绑定人被误提醒、超时记录误落，且替回人毫无体现。实际业务中替回常见，统计与提醒应反映"客户已有人应答"的事实。

## What Changes

口径重定义（用户锁定）：

- **等待终点放开**：回合的有效回复从"机器人或绑定并集内员工"改为"机器人或**任一员工**"。任一员工回复即结束等待、回合闭合，先于阈值到达则不产生超时。
- **替回回合"三不"**：首条有效回复来自**非绑定员工**（替回）的回合——
  - 不提醒（回合闭合，不进超时扫描；已发出的提醒消息无法撤回，属接受行为）；
  - 超时记录**移除**（该回合已落的 pending 记录删除，而非回填已回复）；
  - **不纳入任何统计**：不产生时长/超时/未回复指标，不进 KPI 计数、超时会话清单、员工时效双轨，不归因到替回人或绑定人。
- **照旧部分**：绑定员工回复的回合统计与归因（实际回复人）不变；机器人回复仍算有效回复（机器人回复数口径不变）；真超时（无人回复）时提醒路由与超时记录归属绑定人不变；未绑定群处理维持现状；绑定模型与解析链路不动。
- **存量翻新**：既有报告事件为旧口径，需按日期范围重跑报告生成以统一口径（KPI 超时数/未回复数将下降，属预期）。

不涉及存储结构变更、接口契约变更。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-reply-timeout-metric`: 「超时为纯等待时长单一口径」的配对终点重定义（绑定人首回复 → 任一我方侧首回复）；新增"替回回合不纳入统计"需求。
- `reply-timeout-reminder`: 「有效回复判定」重定义（任一员工回复闭合回合）；「超时事件记录」按回复人类型区分回填（绑定人/机器人）与移除（非绑定员工）。

> 归档顺序依赖：`reply-timeout-reminder` capability 由在途 change `reply-timeout-reminder`（11/13）与 `reply-timeout-rules`（11/14）叠加产生，尚未归档入主 specs。本 change 的 delta 基于二者叠加后的 requirement 文本编写，**须在这两个 change 归档之后再归档本 change**。

## Impact

- **backend 配对与事件**：`app/services/chat_analysis_pairing.py`（`_is_valid_reply` 放开绑定过滤）、`app/services/chat_analysis_report.py`（`_build_events` 替回回合不落事件；顺带修正"机器人回复被忽略"的错误注释）、`app/services/attribution_strategy.py`（聚合算法不变，输入自然收窄）。
- **backend 回合与记录**：`app/services/reply_timeout_processor.py`（任一员工闭合回合；非绑定员工闭合时删除该回合 pending 记录，替代 `_mark_events_replied` 的回填）、`app/services/reply_timeout_remind.py`（不改，路由与落库归绑定人不变）、`consumer/chat_incremental_consumer.py`（`ignored_staff` 汇总键移除）。
- **自动继承新数据**：overview KPI、超时会话清单、员工时效双轨、导出 xlsx、分享页静态 HTML、月报重放——无代码改动，数据断言类测试需更新。
- **测试**：`test_chat_analysis_pairing.py`（补任一员工/替回用例）、`test_reply_timeout_processor.py`（`test_unbound_staff_reply_ignored` 必改）、`test_chat_analysis_report_service.py`、`test_chat_incremental_consumer.py` 及数据断言类测试。
- **数据**：无 DDL；部署后按需重跑近期报告（clear_by_date + process_date/process_month）统一口径；超时率/未回复数对账基线将下移，需重新确认基线。
