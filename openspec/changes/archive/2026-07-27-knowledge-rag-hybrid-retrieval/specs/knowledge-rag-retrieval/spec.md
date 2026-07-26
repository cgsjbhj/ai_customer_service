# knowledge-rag-retrieval Specification

## Purpose

智能客服 Agent 的检索增强生成（RAG）能力：对用户提问执行「语义（Qdrant dense）+ 关键词（PG jieba 词级 ILIKE）」混合检索，加权融合后取 top3 作为生成上下文，由 LLM 基于知识库内容增强生成；知识库无相关内容时优雅降级。

## Requirements

### Requirement: 混合检索（dense 语义 + keyword 关键词）

系统 SHALL 对用户 query 同时执行两路检索：

- **dense 语义路**：`embed_text(query)` → Qdrant dense 向量 cosine 检索，过滤 `payload.status == 1`，召回 `RAG_CANDIDATE_LIMIT`（默认 10）条。
- **keyword 关键词路**：query 经 jieba 分词（过滤单字/空白）→ PG 对 `question` 与 `original_text` 两字段做词级 OR ILIKE → 打分 `命中 token 数 / query token 数` → 召回 `RAG_CANDIDATE_LIMIT` 条，过滤 `status = 1`。

系统 MUST NOT 使用 Qdrant sparse / on_payload（决策 2 实测 Qdrant 1.18 检索端不可用）。

#### Scenario: 两路检索均命中且部分重叠

- **GIVEN** 知识库已导入若干 FAQ，query 与多条知识语义相关且含匹配关键词
- **WHEN** 系统调用 `retrieval_service.hybrid_search(query)`
- **THEN** 系统分别发起 Qdrant dense 查询与 PG keyword ILIKE 查询，各返回至多 `RAG_CANDIDATE_LIMIT` 条
- **AND** 两路结果按加权融合算法合并（见下一 Requirement）

#### Scenario: 某路无命中

- **GIVEN** query 仅在 dense 路命中，keyword 路（PG ILIKE）返回空
- **WHEN** 系统执行混合检索
- **THEN** 融合仅基于 dense 路归一化分数，keyword 贡献为 0
- **AND** 不报错，返回融合后结果

#### Scenario: keyword 路 jieba 分词后词级匹配

- **GIVEN** query = "采购入库单据在哪审核"，知识库有 `original_text` 含"采购入库"和"单据"的 FAQ
- **WHEN** keyword 路执行
- **THEN** jieba 分词得 tokens（如 ["采购","入库","单据","审核"]，过滤单字"在""哪"）
- **AND** 对每个 token 在 `question` 与 `original_text` 上做 OR ILIKE，命中越多打分越高

### Requirement: 加权融合算法

系统 SHALL 对两路检索结果各自做 min-max 归一化到 `[0,1]`，按 `RAG_DENSE_WEIGHT`（默认 0.6）与 `RAG_KEYWORD_WEIGHT`（默认 0.4）加权累加（同一 `knowledge_id` 在两路均出现则分数相加），过滤融合分 `< RAG_SCORE_THRESHOLD`（默认 0.4）的结果，按融合分降序取 `RAG_TOP_K`（默认 3）条。

归一化边界：当某路候选数为 1，或该路所有候选分数相同（`max == min`）时，归一化分数 SHALL 记为 `1.0`，禁止除零。

#### Scenario: 标准加权融合

- **GIVEN** dense 路命中 3 条（归一化分 1.0/0.8/0.5），keyword 路命中 2 条（归一化分 1.0/0.6），其中 1 条 id 与 dense 重叠（dense=0.8, keyword=0.6）
- **WHEN** 系统执行融合
- **THEN** 重叠 id 的融合分 = `0.6×0.8 + 0.4×0.6 = 0.72`
- **AND** 仅 dense 命中 id 的融合分 = `0.6×归一化分`
- **AND** 融合分 < 0.4 的候选被丢弃
- **AND** 最终按融合分降序返回前 3 条

#### Scenario: 单路单命中归一化

- **GIVEN** keyword 路仅命中 1 条
- **WHEN** 系统对该路归一化
- **THEN** 该条归一化分记为 1.0（不除零）

#### Scenario: 阈值过滤致结果为空

- **GIVEN** 所有候选融合分均 < `RAG_SCORE_THRESHOLD`
- **WHEN** 系统执行融合
- **THEN** 返回空列表（触发降级，见「空检索降级」Requirement）

### Requirement: Agent 检索节点集成

`customer_service` Agent 的 graph SHALL 包含 `retrieve` 节点，位于 `entry` 之后、`generate`（原 `llm_call`）之前。`retrieve` 节点 MUST 取会话末条用户消息作为 query，调用 `retrieval_service.hybrid_search`，将 top3 结果（含 `question`/`answer`/`score`）写入 `state.retrieved_context`。

`generate` 节点 SHALL 将 `retrieved_context` 注入 system prompt 的【知识库】区段，约束 LLM 「严格依据知识库回答，无相关内容则如实告知」。

#### Scenario: 命中知识后增强生成

- **GIVEN** 用户提问 "采购入库单据在哪里审核"，知识库有对应 FAQ
- **WHEN** Agent 执行 graph
- **THEN** `retrieve` 节点命中 ≥1 条知识写入 `retrieved_context`
- **AND** `generate` 节点的 prompt 含【知识库】区段
- **AND** LLM 回复内容基于命中的 FAQ 答案

#### Scenario: retrieve 节点异常不阻断生成

- **GIVEN** `retrieval_service` 抛出异常（如 Qdrant 不可用）
- **WHEN** Agent 执行 graph
- **THEN** `retrieve` 节点捕获异常并记日志，`retrieved_context` 置空
- **AND** graph 继续执行 `generate`（降级为无知识库回答）

### Requirement: 空检索降级

当 `retrieved_context` 为空（无融合分 ≥ 阈值的结果）时，`generate` 节点的 system prompt SHALL 退化为「知识库未命中，请告知用户暂未收录该问题，建议联系人工客服，禁止编造」。

#### Scenario: 知识库无相关内容

- **GIVEN** 用户提问内容知识库未收录，融合后无 score ≥ 0.4 的结果
- **WHEN** Agent 执行 graph
- **THEN** LLM 回复包含「暂未收录 / 建议联系人工客服」语义
- **AND** 不输出知识库中不存在的内容

### Requirement: dense 路悬空 point 防御

dense 路命中的 id 在 PG 回查 `question`/`answer` 时若返回 `None`（记录已物理删除、Qdrant 残留悬空 point），系统 MUST 过滤该 id，不得让悬空数据进 context。

#### Scenario: 悬空 point 被过滤

- **GIVEN** Qdrant point id=42 对应的 PG 记录已被物理删除
- **WHEN** dense 路命中 id=42 且回查 PG
- **THEN** 该 id 被过滤，不进 `retrieved_context`

### Requirement: 召回统计回写

`retrieve` 节点命中知识后，SHALL 异步将命中的 `knowledge_id` 列表在 PG `knowledges.recall_count` 上 +1。回写失败 MUST 仅记日志，不影响回答链路。

#### Scenario: 命中后 recall_count 递增

- **GIVEN** 某 knowledge 记录 `recall_count = 5`
- **WHEN** 该记录被一次检索命中
- **THEN** 该记录 `recall_count` 变为 6
- **AND** 即使回写异常，用户仍收到 Agent 回答

### Requirement: 检索参数可配置

所有检索参数（`RAG_DENSE_WEIGHT`、`RAG_KEYWORD_WEIGHT`、`RAG_TOP_K`、`RAG_SCORE_THRESHOLD`、`RAG_CANDIDATE_LIMIT`）SHALL 从 `app.core.config.settings` 读取，禁止在业务代码中硬编码。

#### Scenario: 调整阈值生效

- **GIVEN** `.env` 设置 `RAG_SCORE_THRESHOLD=0.5`
- **WHEN** 系统执行融合
- **THEN** 融合分 ∈ [0.4, 0.5) 的候选被过滤（较默认 0.4 更严格）
