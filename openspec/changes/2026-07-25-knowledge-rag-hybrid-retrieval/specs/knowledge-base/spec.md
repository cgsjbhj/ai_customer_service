# knowledge-base Specification (Delta)

> 本文件仅描述 `2026-07-25-knowledge-rag-hybrid-retrieval` change 对既有 `knowledge-base` 能力的**修改部分**（「向量化存储」Requirement 维持纯 dense + payload 6 字段；原计划的 sparse 升级已实测失败回退，见 design 决策 2）。其余 Requirement（文件格式支持、上传导入、去重、消费者、分页、状态、逻辑删除）保持不变，见 `openspec/specs/knowledge-base/spec.md`。

## Requirements

### Requirement: 向量化存储（维持纯 dense + 6 字段 payload）

系统 SHALL 对每段文本调用向量化服务（`embed_texts`）生成 dense 向量，写入 Qdrant 单 dense collection（`size=1024, distance=COSINE`）。**MUST NOT 引入 sparse / on_payload**（决策 2 实测 Qdrant 1.18 检索端不可用）。

每个 point 的 payload MUST 保持现有 6 字段：`knowledge_id`、`knowledge_base_id`、`file_name`、`business_module`、`status`、`uploader`。原始文本（`question`/`answer`/`original_text`）SHALL 留 PG，不进 payload。

#### Scenario: 导入后 Qdrant 含 dense 向量 + 6 字段 payload

- **GIVEN** 上传并成功导入一个含 5 条 FAQ 的 TXT 文件
- **THEN** Qdrant 集合存在 5 个 point
- **AND** 每个 point 的 payload 含 6 字段（`knowledge_id`/`knowledge_base_id`/`file_name`/`business_module`/`status`/`uploader`），**不**含 `question`/`answer`/`original_text`/`keywords`
- **AND** 集合仅配置 dense（1024 维 cosine），无 sparse

#### Scenario: 检索后用共享 id 回查 PG 取文本

- **GIVEN** Qdrant point 的 `id` 与 PG `knowledges.id` 共享（应用层关联）
- **WHEN** 检索返回 top3 的 id
- **THEN** 系统用 `SELECT question, answer FROM knowledges WHERE id IN (...)` 回查 PG 拼 context
- **AND** 回查为 `None`（记录已物理删除的悬空 point）的 id 被过滤，不进 context

> 关键词检索（keyword 路）不经 Qdrant，由 PG jieba 词级 ILIKE 承担，详见 `knowledge-rag-retrieval` spec。
