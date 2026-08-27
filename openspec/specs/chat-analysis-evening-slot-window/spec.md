# chat-analysis-evening-slot-window Specification

## Purpose

聊天分析报告的晚间（evening）时段窗口延长到 24:00，覆盖 18:30 之后的客户消息。

## Requirements

### Requirement: 晚间时段窗口

聊天分析报告的晚间（evening）时段窗口 SHALL 为 18:30-24:00（上海时区），即 `_slot_window_ms` 对 `evening` 返回的下界为当日 18:30、上界为次日 00:00 的毫秒时间戳。`SLOT_LABELS["evening"]` 与前端时段选项文案 MUST 显示为「晚间(18:30-24:00)」。

#### Scenario: 晚间窗口边界

- **WHEN** 在 2026-08-06 调用 `process_slot(date(2026,8,6), "evening")`
- **THEN** `slot_start_ms` 对应 2026-08-06 18:30:00 CST，`slot_end_ms` 对应 2026-08-07 00:00:00 CST

#### Scenario: 21 点后消息纳入

- **WHEN** 一条客户提问的 msgtime 落在 21:30 CST
- **THEN** 该消息落在晚间时段窗口内，参与配对、时效统计与 LLM 分析

#### Scenario: 前端选项文案

- **WHEN** 渲染时段下拉
- **THEN** 晚间选项 label 为「晚间 (18:30-24:00)」
