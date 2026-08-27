# chat-analysis-llm-usage Specification

## Purpose
六维 LLM 分析的分批合并调用、结果拆解与批次失败降级。

## Requirements
### Requirement: 六维分析分两批合并调用

诉求、情绪、客户分层（客户视角批）与服务效果、产品问题、风险（问题视角批）SHALL 各自合并为一次 map_reduce 调用链：同一份 transcript 切块后，每 chunk 对每批发起 1 次结构化调用（两批可并行），而非每维度独立调用。单 chunk 每批调用次数 SHALL 从 6 次（每维度 1 次）降至 2 次。

#### Scenario: 每 chunk 仅两次维度调用

- **WHEN** 某时段 transcript 切成 3 个 chunk
- **THEN** 6 维分析共发起 6 次 chunk 级调用（批 A 3 次 + 批 B 3 次），而非原 18 次

#### Scenario: 两批并行执行

- **WHEN** 批 A 与批 B 的 chunk 调用就绪
- **THEN** 两批调用受同一并发上限约束并行执行，互不阻塞

### Requirement: 合并结果拆解与 reduce 逻辑复用

合并调用返回的批量结果 SHALL 拆解为各维度的原有 Pydantic 模型实例；各维度 SHALL 继续走原有 reduce 逻辑（证据校验 `_filter_evidence`、来源反查与名称回填、诉求跨块主题合并 `_consolidate_topics`、客户分层去重），最终各维度输出契约（报告内容结构）SHALL 与合并前一致。

#### Scenario: 批 A 结果拆解后走各自 reduce

- **WHEN** 批 A 某次调用返回 demand + sentiment + segmentation 合并 JSON
- **THEN** 拆出三个维度模型实例，demand 走主题合并与来源反查，sentiment 走名称回填，segmentation 走客户去重

#### Scenario: 报告内容结构不变

- **WHEN** 合并调用上线后生成时段报告
- **THEN** 报告各维度字段结构与合并前完全一致（仅 LLM 调用组织方式变化）

### Requirement: 批次失败降级

单批某 chunk 调用失败 SHALL 沿用 map_invoke 的"丢弃失败 chunk 不阻断"语义；某维度全部 chunk 失败时该维度输出空模型实例（与原独立调用失败行为一致），其余维度与报告其余部分不受影响，失败批与维度 SHALL 记录 WARNING 日志。

#### Scenario: 批 A 全部失败不影响批 B

- **WHEN** 批 A 所有 chunk 调用失败，批 B 成功
- **THEN** demand/sentiment/segmentation 输出空实例，service_quality/product_issues/risk 正常产出，报告生成不中断

#### Scenario: 单 chunk 失败仅丢该 chunk

- **WHEN** 批 B 3 个 chunk 中 1 个失败
- **THEN** 批 B 其余 2 个 chunk 的三维结果正常参与 reduce
