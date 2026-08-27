# 夜间报告时段延长到 24:00

## Why

业务夜间值守实际延续到 24:00，当前晚间时段（18:30-21:00）漏掉 21:00-24:00 的会话，导致员工时效、超时统计、诉求分析都缺失这段数据。

## What Changes

- 后端 `TIME_SLOTS["evening"]` 由 `(18, 30, 21, 0)` 调整为 `(18, 30, 24, 0)`
- 后端 `SLOT_LABELS["evening"]` 文案改为「晚间(18:30-24:00)」
- 前端 `SLOT_OPTIONS` 晚间选项文案同步改为「晚间 (18:30-24:00)」
- 已生成的旧报告不受影响；重跑后才覆盖 21:00-24:00 窗口

## Capabilities

### New Capabilities

- `chat-analysis-evening-slot-window`: 晚间时段窗口定义为 18:30-24:00

### Modified Capabilities

（无）

## Impact

- 后端 `app/services/chat_analysis_report.py` 两处常量
- 前端 `src/api/modules/chat-analysis-report.ts` 一处选项文案
- 无 DB schema / API 契约变更（time_slot 仍为 `evening` 字符串值）
- 历史报告需重跑才能覆盖新窗口
