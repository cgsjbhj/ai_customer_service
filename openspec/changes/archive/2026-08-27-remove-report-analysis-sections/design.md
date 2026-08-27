## Context

聊天记录分析报告当前包含 11 个前端模块（overview / behavior / staff / volume / demand / sentiment / service / product / risk / segmentation / timeout），其中 6 个 LLM 分析维度通过两次批量调用完成：

- **批 A（客户视角）**：诉求 + 情绪 + 客户分层 → `CustomerViewBatchResult`
- **批 B（问题视角）**：服务效果 + 产品问题 + 社群风险 → `IssueViewBatchResult`

存储层为 `chat_analysis_report` 表的 6 个 JSON 列；API 层为 6 个独立模块端点 + `module-status` 信号端点；前端为折叠面板 + 按需懒加载。

本次移除其中三个板块：**客户情绪分析（sentiment）、社群风险（risk）、客户分层画像（segmentation）**。用户已确认：代码全链路移除，但**数据库列保留不删**（无 alembic 迁移，历史数据不动）。

## Goals / Non-Goals

**Goals:**

- 报告生成不再对 sentiment / risk / segmentation 三个维度发起 LLM 分析，降低 token 消耗
- 前端报告页与 Markdown 报告不再展示三个板块，剩余章节自动重编号
- API 层移除 3 个模块端点，`module-status` 移除 3 个信号字段
- 代码全链路清理（schemas / prompts / service / endpoints / 前端 API 与视图 / 测试）

**Non-Goals:**

- 不删除数据库列、不写 alembic 迁移（历史数据保留）
- 不改动其他 8 个模块的分析逻辑与展示
- 不处理历史报告的 Markdown 内容（历史报告原样保留，仍含旧章节）

## Decisions

### D1：批 A / 批 B 保留双批结构，仅裁剪维度，不合并为单批

- 批 A 仅输出 `demand`，批 B 仅输出 `service_quality` + `product_issues`
- **理由**：合并为单批会使单次提示词输出 token 过大、JSON 解析失败重试成本高；现有双批并发结构不变，改动面最小
- **备选**：合并为单批单次调用（省一次调用开销）——被否，输出体积过大风险

### D2：LLM 批量提示词同步裁剪而非仅忽略输出

- `CUSTOMER_VIEW_BATCH_PROMPT` 删除 `sentiment` / `segmentation` 的指令与输出 key；`ISSUE_VIEW_BATCH_PROMPT` 删除 `risk`
- **理由**：仅忽略输出仍会让模型生成对应内容，token 消耗不降；必须从提示词层面移除

### D3：Pydantic 结果模型删除三个维度的 schema 类，批次结果模型删除对应字段

- 删除 `SentimentItem` / `SentimentSummary` / `SentimentAnalysisResult` / `RiskEvent` / `RiskAnalysisResult` / `CustomerSegment` / `CustomerSegmentationResult`
- `CustomerViewBatchResult` 仅保留 `demand`；`IssueViewBatchResult` 仅保留 `service_quality` / `product_issues`
- **理由**：模型残留会导致提示词裁剪后校验失败（缺 key 报 ValidationError）

### D4：ORM 模型字段保留，仅更新注释标记停用

- `sentiment_analysis_json` / `risk_analysis_json` / `customer_segmentation_json` 三列保留在 `ChatAnalysisReport` 模型中
- **理由**：删字段会让 `alembic autogenerate` 产出 DROP COLUMN 迁移，与「不删列」决策冲突；保留字段保证模型与物理表结构一致。服务层不再写入这三列（生成新报告时保持 NULL）

### D5：API 端点直接删除（BREAKING），不做兼容期

- 删除 `/chat-analysis/sentiment`、`/chat-analysis/risk`、`/chat-analysis/segmentation`
- `module-status` 响应删除 `sentiment` / `risk` / `segmentation` 字段
- **理由**：前后端同仓同发，无外部调用方；保留死端点徒增维护成本

### D6：Markdown 章节重编号

- 移除「四、客户情绪分析」「七、社群风险」「八、客户分层画像」后，剩余章节连续编号：一览图一 / 行为数据二 / 诉求三 / 服务效果四 / 产品问题五 / …后续章节顺延
- 前端折叠板块编号同步调整
- **理由**：跳号（四、五、七…）观感差；新报告编号连续，历史报告不重算

### D7：`chat-analysis-item-attribution` 规范中引用「客户情绪分析表格列序」仅为参照描述，不构成依赖

- 该 spec 的需求本身不涉及情绪数据，无需 delta；实现时只需删代码，不动该 spec

## Risks / Trade-offs

- [风险] 前后端非同时部署的窗口期内，旧前端调用已删除端点报 404 → 缓解：同仓 monorepo 同次发布，窗口极短；前端已对模块加载失败有空态兜底
- [风险] 历史报告的 module-status 仍会对三列旧数据返回…不会——字段直接从响应删除，前端也不再读取，历史数据静默不可见（符合预期）
- [风险] LLM 输出偶发仍带 sentiment 等多余 key → 缓解：Pydantic 模型删除字段后多余 key 默认忽略（CSTBaseModel 非禁止额外字段），解析不受影响；实现时验证该行为
- [权衡] 保留三列造成「列在库中但无代码读写」的语义噪音 → 用户已明确接受，换取零迁移风险与历史数据可追溯

## Migration Plan

1. 后端与前端同分支修改、同次发布，无需灰度
2. 部署后新生成报告不再包含三个维度数据（三列为 NULL）
3. 回滚策略：还原代码即可，数据库无变更；回滚后旧报告数据仍完整可展示
