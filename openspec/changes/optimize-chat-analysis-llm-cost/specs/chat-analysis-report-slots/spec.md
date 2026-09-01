# 日报 LLM 分析按日期单次执行

## ADDED Requirements

### Requirement: LLM 分析按日期单次执行并三槽复用

`process_date` SHALL 将消息意图分类与三维 LLM 分析提升到 date 级执行一次，三个时段（day/evening/night）报告 SHALL 复用同一份 LLM 分析结果与意图排除集；时段级处理仅保留配对事件、行为聚合、KPI 统计与落库。date 级分析 SHALL 沿用 `source_fingerprint` 幂等（指纹一致且 succeeded 时复用已落库结果、跳过 LLM 调用），`clear_existing=True` 时强制重跑。

#### Scenario: 三槽仅触发一次 LLM 分析

- **WHEN** `daily_chat_analysis_report` 处理某日数据（day+evening+night 三槽）
- **THEN** 意图分类与三维分析各只执行一次，三槽报告中的 LLM 分析段内容一致，意图排除集对三槽配对同时生效

#### Scenario: 指纹未变时重跑不重复计费

- **WHEN** 同一日期因故再次执行 `process_date` 且源数据指纹与已成功报告一致
- **THEN** 跳过 LLM 调用直接复用结果，无新增 token 消耗

#### Scenario: 单槽手动重跑兼容

- **WHEN** 运维单独重跑某一时段（`process_slot` 直调）
- **THEN** 该槽仍可独立完成完整流程（含必要的 LLM 分析），行为不回归

#### Scenario: LLM 失败不阻断报告

- **WHEN** date 级 LLM 分析失败
- **THEN** 三槽报告仍生成（LLM 段为空结果），`last_error` 记录异常类型，任务状态为降级成功而非失败
