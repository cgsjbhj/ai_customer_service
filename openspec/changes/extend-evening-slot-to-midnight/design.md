# 设计：夜间报告时段延长到 24:00

## Context

`TIME_SLOTS` 控制聊天分析报告每个时段的扫描窗口（毫秒时间戳），`_slot_window_ms` 据此生成 `slot_start_ms / slot_end_ms` 用于配对、事件落库、行为统计、LLM transcript 切片。当前 `evening = (18, 30, 21, 0)` 截断在 21:00，业务实际夜间值守到 24:00。

## Goals / Non-Goals

**Goals:** 晚间窗口覆盖到当日 24:00（即次日 00:00 边界），文案同步更新。

**Non-Goals:** 不改 day 时段；不引入新的时段（如 night）；不改 time_slot 枚举值（仍为 `day`/`evening` 字符串）。

## Decisions

### D1：用 `(18, 30, 24, 0)` 而非新增 hour=24 的特殊处理

`_slot_window_ms` 内部用 `datetime(report_date.year, .month, .day, sh, sm, tzinfo=CST)` 构造；Python `datetime` 允许 `hour=24`，等价于次日 00:00。直接调常量即可，无需改 `_slot_window_ms` 实现。

### D2：文案贯穿三处

后端 `SLOT_LABELS`（用于 Markdown 报告头与日志）、前端 `SLOT_OPTIONS`（下拉选项）。两处保持一致。

## Risks / Trade-offs

- [窗口变大，晚间 LLM transcript 变长] — 已有 `_split_transcript` 自适应切块，无影响
- [历史晚间报告不含 21:00-24:00 数据] — 需 `process_date(clear_existing=True)` 重跑

## Migration Plan

代码上线后，对需要回填的日期用 `process_date(report_date, clear_existing=True)` 重跑晚间时段即可。

## Open Questions

（无）
