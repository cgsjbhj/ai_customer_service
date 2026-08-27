# chat-analysis-diagnostics Specification

## Purpose
聊天分析报告链路的可诊断性：LLM 分析失败原因与各报告时段执行过程可追踪。

## Requirements
### Requirement: LLM 分析失败可诊断
系统 MUST 在 LLM 分析调用失败时记录可插值的结构化日志，至少包含报告日期、时段、分析维度、分块序号、输入字符数、异常类型及异常详情。

#### Scenario: LLM 分块调用连接超时
- **WHEN** 某分析维度的 LLM 分块调用抛出连接或超时异常
- **THEN** 日志记录该时段、维度、分块和真实异常类型，并包含异常 traceback

### Requirement: 报告时段执行可追踪
系统 SHALL 在每个报告时段开始及结束时记录结构化执行日志；结束日志 MUST 包含处理结果、群数、事件数和耗时。

#### Scenario: 时段报告执行完成
- **WHEN** day 或 evening 时段报告处理结束
- **THEN** 日志记录该时段的 succeeded、skipped 或 failed 结果及执行摘要
