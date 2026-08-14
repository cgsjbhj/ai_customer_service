# 聊天分析报告新增凌晨时段（00:00-09:00）+ 绑定组 night 值班

## Why

当前聊天分析报告只有 白天(09:00-18:30) / 晚间(18:30-24:00) 两个时段。00:00-09:00 的客户咨询消息不归属任何时段：

- 配对事件层面：question 落在 00:00-09:00 的回合不进任何时段的事件表（除非 reply 跨接落入 day/evening 窗口），凌晨的响应时效、超时、漏接完全不可见；
- 业务上凌晨值班（机器人或值班员工）的服务质量需要独立度量。

同时，绑定组值班时段目前仅支持 day / evening / all。新增凌晨报告时段后，若绑定组不支持 night 值班配置，凌晨时段的员工归属只能靠 `all` 兜底，无法精细配置凌晨值班人员。

## What Changes

- 报告时段新增 `night`（凌晨 00:00-09:00，上海时区）：`TIME_SLOTS` / `SLOT_LABELS` 常量、报告生成 CLI `--slot` 选项、schema 描述、模型注释同步更新。
- 凌晨消息归属**当天报告**（8月14日 00:00-09:00 → 8月14日 报告的 night 时段），与现有 day/evening 的 msgtime 落窗规则一致，不改 `_slot_window_ms` 跨日逻辑。
- 每日 03:00 定时任务 `process_date` 自动覆盖 night 时段（遍历 `TIME_SLOTS` 键，无需改调度代码）。
- 绑定组值班时段新增 `night` 选项：后端模型/Schema 描述、前端绑定组管理页下拉与标签同步；`resolve_responders` 的 `[time_slot, 'all']` 匹配逻辑天然兼容，无需改动。
- 前端报告页 `TimeSlot` 类型与 `SLOT_OPTIONS` 增加凌晨选项（下拉只展示后端返回的有数据时段，自动适配）。
- 无 DB schema 变更（`time_slot` 为 String(16)，足够存 `"night"`）。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-report-slots`：时段枚举从 {day, evening} 扩展为 {day, evening, night}；新增凌晨窗口定义与归属规则。
- `binding-group-duty-slots`：值班时段从 {day, evening, all} 扩展为 {day, evening, night, all}。

## Impact

- **后端代码**：`app/services/chat_analysis_report.py`（TIME_SLOTS/SLOT_LABELS）、`app/models/chat_analysis_report.py`（列注释）、`app/schemas/chat_analysis_report.py`（字段描述）、`scripts/run_chat_analysis_report.py`（--slot choices）、绑定组模型/Schema 注释与描述。
- **前端代码**：`frontend/src/api/modules/chat-analysis-report.ts`（TimeSlot/SLOT_OPTIONS）、`frontend/src/api/modules/binding-group.ts`（BindingTimeSlot）、`frontend/src/views/binding-groups/BindingGroupsView.vue`（标签/选项）。
- **无需改动**：配对窗口逻辑（参数化）、repository 聚合（按字符串过滤）、各查询端点与 module-status、调度任务注册、Excel 导出。
- **历史数据**：历史日期无 night 时段报告；如需回溯需用 `run_chat_analysis_report.py --slot night` 补跑（LLM 分析部分因 source_fingerprint 幂等不会重复消耗，仅配对/统计增量生成）。
- **已知行为保持**：day/evening/night 三份报告的 LLM 分析与行为统计仍基于全天消息（现状），本变更不引入按时段切片 LLM 输入的行为变更。
