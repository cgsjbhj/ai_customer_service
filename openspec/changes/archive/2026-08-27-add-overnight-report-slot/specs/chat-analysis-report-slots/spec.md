# chat-analysis-report-slots 规格增量

## ADDED Requirements

### Requirement: 凌晨报告时段

系统 SHALL 支持 `night` 报告时段，窗口为上海时区 00:00-09:00，消息按 msgtime 归属**当天**报告（左闭右开 `[00:00, 09:00)`）。

#### Scenario: 时段常量定义

- **WHEN** 查看 `TIME_SLOTS` / `SLOT_LABELS`
- **THEN** 存在 `"night": (0, 0, 9, 0)` 与 `"night": "凌晨(00:00-09:00)"`

#### Scenario: 凌晨消息归属当天报告

- **WHEN** 消息 msgtime 为 2026-08-14 05:30（上海时区）
- **THEN** 其归属 report_date=2026-08-14、time_slot=night 的窗口

#### Scenario: 窗口边界

- **WHEN** 消息 msgtime 恰好为 09:00:00
- **THEN** 归属 day 时段而非 night（左闭右开）
- **WHEN** 消息 msgtime 恰好为 00:00:00
- **THEN** 归属 night 时段

#### Scenario: 跨接回合归属

- **WHEN** 某回合 question 在 08:55、reply 在 09:05
- **THEN** 该回合同时满足 night（question 在窗内）与 day（reply 在窗内）的配对规则，与现有跨接语义一致

#### Scenario: 定时任务自动生成

- **WHEN** 每日 03:00 `daily_chat_analysis_report` 任务执行 `process_date`
- **THEN** 自动生成前一日的 day / evening / night 三个时段报告

#### Scenario: 手动补跑指定凌晨时段

- **WHEN** 执行 `run_chat_analysis_report.py --date 2026-08-13 --slot night`
- **THEN** 仅生成/重建 2026-08-13 的 night 报告

#### Scenario: 前端时段下拉

- **WHEN** 某日期存在 night 时段报告
- **THEN** 报告页时段下拉显示「凌晨 (00:00-09:00)」选项且可正常查询各模块
- **WHEN** 某日期不存在 night 时段报告
- **THEN** 下拉不显示该选项

## MODIFIED Requirements

（无既有 spec 文件，时段行为首次规约即上方 ADDED）

## Removed Requirements

（无）
