## Context

RAG 链路分两半。前半段（导入）已就绪：

- `POST /knowledge/import`（`endpoints/knowledge.py`）→ 存盘 → Redis Stream。
- `KnowledgeImportConsumer`（`consumer/knowledge_import_consumer.py`）→ `knowledge_service.execute_import()`：`TxtStrategy` FAQ 感知切分 → MD5 去重 → `embed_texts()` → PG `Knowledge`（含预留 `question`/`answer`/`recall_count`/`hotness`）+ Qdrant upsert。
- Embedding：阿里百炼 `text-embedding-v3`，1024 维。LLM：`deepseek-v4-flash`（DeepSeek）。
- Qdrant 服务端 **1.18.2**（实测：`on_payload` sparse 检索端不可用，见决策 2，故本 change 关键词路不走 Qdrant）。
- `core/qdrant.py` 现为 `VectorParams(size=1024, distance=COSINE)` 单 dense；payload 仅 `{knowledge_id, knowledge_base_id, file_name, business_module, status, uploader}`，无文本。

后半段（检索 + 生成）缺口：无 `retrieval_service`、Agent graph 无检索节点、无关键词检索能力。

本 change 收敛三件事：① 新增检索 service（Qdrant dense 语义 + PG jieba 关键词 混合检索 + 自实现加权融合）；② Agent graph 接入 retrieve 节点 + generate prompt 注入 context；③ 配置项与 tokenizer 基础设施。

## Goals / Non-Goals

**Goals**

- 用户提问经 dense（Qdrant 语义 0.6）+ keyword（PG jieba 词级 ILIKE 0.4）混合检索，归一化加权融合，过滤 `score < 0.4`，取 top3 作为生成 context。
- 关键词检索用 jieba 分词 query + PG 对 `question`/`original_text` 词级 ILIKE + 命中 token 数打分。
- Agent 改造为 `entry → retrieve → generate`，检索结果注入 system prompt。
- 检索为空时优雅降级（告知用户知识库无相关内容）。
- 检索参数（权重、topK、阈值、各路召回数）走 `settings`，不硬编码。

**Non-Goals**

- 不改前端（对话契约不变，RAG 是 Agent 内部能力）。
- 不做多知识库路由（本期固定用 `settings.QDRANT_COLLECTION` 单 collection）。
- 不做 query 改写 / HyDE / 多轮 query 聚合（纯单轮检索）。
- 不做重排模型（rerank）—— top3 由融合分数决定。
- 不做召回结果按 `hotness`/`recall_count` 二次加权（仅回写 `recall_count` 统计，留作后续）。
- 不改 TXT/CSV/Excel 切分策略（导入侧行为不变）。
- **不引入 Qdrant sparse / on_payload**（实测 1.18 不可用，见决策 2）。
- **不加 PG `keywords` 列 / 无 alembic migration**（本期 FAQ 678 条实时分词 + ILIKE 足够；万条+再优化）。
- 不顺带修复既有 10 个失败测试（用户另开 change）。

## Decisions

### 决策 1：检索分层 —— 新增 `retrieval_service`，与 `knowledge_service` 解耦

`knowledge_service` 职责是「写入」（导入/编辑/状态/删除），`retrieval_service` 职责是「读取」（dense 检索 + keyword 检索 + 融合）。`retrieval_service` 依赖 `core/qdrant.py`（dense 检索）、`embedding_service`（query 向量化）、`tokenizer`（query 分词）、`KnowledgeRepository`（keyword ILIKE + 回查文本 + recall 统计），不调 `knowledge_service`。

`KnowledgeRepository` 新增 `batch_get_active_by_ids`（dense 路回查 question/answer + 悬空 point 存在性校验）与 `increment_recall`（统计回写）。

### 决策 2：Qdrant collection 保持纯 dense（sparse/on_payload 方案实测失败后回退）

**原计划**用 dense + sparse(on_payload BM25) 双向量。**2026-07-25 编排批次 1 实测推翻**：

- qdrant-client **1.18** 的 `SparseIndexParams` 未暴露 `on_payload`（模型 `extra="forbid"`），`modifier` 在 `SparseVectorParams` 顶层而不在 `SparseIndexParams`。
- curl 实测 Qdrant 服务端 1.18.2：`PUT /collections` 带 `sparse_vectors.keywords.index.on_payload=true` 返回 200（建集合 OK），但 `POST /points/query` 传文本字符串 query 返回 **400 "Expected some form of vector, id, or a type of query"**；且 client `query_points` 的 `query` 参数类型不含 `str`。
- 结论：on_payload 在 1.18 是**半成品**——写入端能从 payload 自动建 sparse 索引，但检索端无法用文本 query（客户端又无法预知服务端 token id 来构造 SparseVector）。索引建了却查不了，故 qdrant-client 1.18 移除了 `on_payload`。

**最终**：collection 保持现有纯 dense 配置（`VectorParams(size=1024, distance=Distance.COSINE)`），**不引入 sparse**。关键词检索（0.4 权重路）改由 PG 承担（决策 3）。`core/qdrant.py` 维持现状（批次 1-B 的 hybrid 改动回退为纯 dense 原状）。

### 决策 3：关键词检索用 PG + jieba 词级 ILIKE（弃用 Qdrant sparse）

新增 `app/services/tokenizer.py`：

```python
import jieba


def tokenize(text: str) -> List[str]:
    """jieba 精确模式分词, 过滤单字/空白 (单字噪声大). 供 PG 关键词检索"""
    return [w for w in jieba.cut(text, cut_all=False) if w.strip() and len(w) > 1]
```

模块 import 时 `jieba.initialize()` 预热（避免首请求卡顿）。

- **检索侧**（`retrieval_service.keyword_search`）：
  1. `tokens = tokenize(query)`（过滤单字/停用词，提高质量）。
  2. PG 词级 ILIKE：对每个 token，对 `question` 与 `original_text` 两字段做 OR ILIKE，整体用 OR 连接：
     `SELECT id, question, answer FROM knowledges WHERE status=1 AND (question ILIKE '%t1%' OR original_text ILIKE '%t1%' OR question ILIKE '%t2%' OR original_text ILIKE '%t2%' ...)`。
  3. 打分：`命中 token 数 / query token 数`（归一化到 [0,1]，直接进融合）。
  4. 取 top `RAG_CANDIDATE_LIMIT`（默认 10）。
- **导入侧**：**不**为关键词检索预计算/存储任何字段（无 `keywords` payload，无新 PG 列）。`tokenizer` 仅用于检索时 query 分词。

**为何 jieba + PG ILIKE 而非 Qdrant BM25**：见决策 2（on_payload 不可用）。jieba 分词后做**词级 ILIKE**，召回比"整串 ILIKE"宽（"采购入库"拆成"采购"/"入库"独立匹配，原文含任一词即命中）。打分用命中词数比例，678 条 FAQ 规模够用。

**为何不存 keywords 列（无 migration）**：本期 FAQ 678 条，检索时实时分词 query + 多 token OR ILIKE 表扫描性能足够。未来上万条再加 GIN/pg_trgm 索引或独立 `keywords` 列（届时 alembic migration）。本期 Non-Goal。

### 决策 4：自实现加权融合（min-max 归一化 + 0.6/0.4 + 阈值 0.4 + top3）

不用 Qdrant 原生 DBRF/RRF，原因：① 用户给定的 `score 阈值 0.4` 在 DBRF 融合后分数量纲上语义不直观；② 自实现权重与阈值语义完全可控可解释；③ 两路归一化后加权是教科书做法，无黑盒。

算法（`retrieval_service.hybrid_search`）：

```
N = settings.RAG_CANDIDATE_LIMIT  # 每路召回, 默认 10
dense_hits   = qdrant.search(dense=query_vec, limit=N, filter status==1)   # Qdrant
keyword_hits = pg.keyword_search(tokens, limit=N)                          # PG ILIKE

# 1. 各路 min-max 归一化到 [0, 1]
norm_dense   = minmax([h.score for h in dense_hits])
norm_keyword = minmax([h.score for h in keyword_hits])

# 2. 加权累加到同一 id (id 在两路可能重叠, 加和)
fused = {}
for h, s in zip(dense_hits,   norm_dense):   fused[h.id] += 0.6 * s
for h, s in zip(keyword_hits, norm_keyword): fused[h.id] += 0.4 * s

# 3. 阈值过滤 + 降序 + top3
final = [(id, score) for id, score in fused.items() if score >= 0.4]
final.sort(key=lambda x: -x[1])
return final[:3]
```

> 归一化与融合逻辑由 backend-dev 在 `retrieval_service.py` 实现（用户决策 2026-07-25：不保留 learning 贡献点，backend-dev 全写）。归一化的边界行为（单命中 / 全同分 `max==min`）MUST 有单测断言覆盖，禁止除零。

**归一化边界**：当某路命中数为 1 或全同分（`max == min`）时，minmax 分母为 0 —— 约定为：单命中记 1.0（强信号），全同分统一记 1.0（无区分度但都算强命中），避免除零。这一约定直接决定「只命中一条 keyword」时是否容易过阈值，需在单测中固化。

**阈值的语义**：`score ≥ 0.4` 作用在**归一化后的融合分**上，取值 [0,1]。0.4 意味着「至少有一路给出中等偏上贡献」—— 若 dense 单路满分 1.0 × 0.6 = 0.6 已过阈值；若两路都弱（如 dense=0.3, keyword=0.3 → 0.3 不到阈值）则丢弃。

### 决策 5：payload 保持 6 字段纯元数据（不存 keywords）

决策 2 弃用 sparse 后，payload 不再需要 BM25 文本源。沿用现有 6 元数据字段：`knowledge_id`、`knowledge_base_id`、`file_name`、`business_module`、`status`、`uploader`。

| 字段 | 用途 |
|------|------|
| `knowledge_id` | 反查/审计（与 point id 同值，双保险） |
| `knowledge_base_id` | 多知识库过滤（预留） |
| `file_name` | 溯源展示 |
| `business_module` | 业务模块过滤 |
| `status` | 检索时过滤启用/禁用（dense 路性能关键） |
| `uploader` | 审计 |

原始文本（question/answer/original_text）始终留 PG：dense 路用 `batch_get_active_by_ids` 回查 question/answer 拼 context（兼做悬空 point 存在性校验）；keyword 路本就从 PG 取。**无 `keywords` 字段、无文本入 payload、无 PG schema 变更、导入侧 `execute_import`/`update_knowledge` 不改 payload 结构**。

### 决策 6：collection 维持现状，不重建

纯 dense 配置与现有 collection 一致，**无需删除重建**。批次 1-B 曾做的 hybrid 改造回退为原始纯 dense（`_ensure_collection` 恢复单 VectorParams 逻辑）。

- 首次导入 FAQ 文件走正常 `POST /knowledge/import` 流程。
- `backend/scripts/reindex_qdrant.py` 作为**可选运维脚本**保留：当 Qdrant 数据损坏/丢失时，从 PG 全量 `Knowledge(status=1)` 重建 dense 向量。幂等可重跑。本期非必需，但批次 6 一并交付。

### 决策 7：Agent graph 改造 `entry → retrieve → generate`

```
现在:  START → entry → llm_call → END
改造后: START → entry → retrieve → generate → END
```

- `state.CustomerServiceState` 新增 `retrieved_context: List[Dict[str,str]]`（每项 `{question, answer, score}`）。
- `retrieve_node`（新增）：取 `messages` 末条 `HumanMessage` 作为 query → `retrieval_service.hybrid_search` → 写入 `state["retrieved_context"]`。检索异常不抛，记日志后 context 置空（降级）。
- `generate_node`（原 `llm_call` 改名）：system prompt 注入 context：

  ```
  【系统指令】你是智能客服。严格依据下方【知识库】回答;知识库无相关内容时如实告知"暂未收录该问题,建议联系人工客服",禁止编造。
  【知识库】(top3, 融合分)
  1. Q: {question} A: {answer}
  ...
  ```

- 边：`entry → retrieve`、`retrieve → generate`、`generate → END`。无条件分支（本期不做「检索置信度低则跳过生成」的路由）。

### 决策 8：空检索降级

`retrieve_node` 若 `hybrid_search` 返回空（无 score ≥ 0.4），`retrieved_context = []`，`generate_node` prompt 退化为「知识库未命中，请告知用户暂未收录」。不在 graph 层做条件路由（保持线性，简单可测）。

### 决策 9：召回统计回写

`retrieve_node` 命中后，异步 `KnowledgeRepository.increment_recall(knowledge_ids)` 给 PG `recall_count += 1`。失败仅记日志，不影响回答链路。本期不用于排序，纯统计埋点，为后续热度加权 RAG 留口子。

## 数据流

```
用户提问 (HumanMessage)
   │
   ▼ entry_node (记录会话)
   │
   ▼ retrieve_node
   │   ├─ dense 路:   embed_text(query) → Qdrant.search(dense, filter status=1) → top10 (score=cosine)
   │   ├─ keyword 路: tokenize(query)→tokens → PG ILIKE question/original_text → 命中token数打分 → top10
   │   ├─ minmax归一化 → 0.6×dense + 0.4×keyword → 过滤<0.4 → top3 id
   │   ├─ dense 路用 batch_get_active_by_ids 回查 PG question/answer (keyword 路已含); 过滤 None (悬空)
   │   └─ 拼 context → state["retrieved_context"]
   │   └─ (异步) PG recall_count += 1
   ▼ generate_node
   │   └─ system_prompt + context + history → DeepSeek → AI 回复
   ▼ END
```

## PG↔Qdrant 关联与一致性边界

### 关联键：共享主键 `id`

PG `knowledges.id`（自增主键）== Qdrant point `id`，两边靠此共享主键在**应用层关联**（PG 与 Qdrant 是独立存储，无法建跨库外键）。payload 中冗余存 `knowledge_id`（值 == id）作双保险。

代码证据：`knowledge_service.execute_import` 中 `db.add(record)` → `db.flush()`（PG 分配 id）→ `PointStruct(id=record.id)`。顺序必须 flush 在前、upsert 在后。

### 职责分工

| 维度 | PG (`knowledges`) | Qdrant (collection) |
|------|-------------------|---------------------|
| 角色 | 事实源 (source of truth) | 派生检索索引（仅 dense） |
| 内容 | 全量字段（文本 + 元数据 + 统计 + 时间戳 + `is_deleted`） | dense 向量 + payload（6 字段纯元数据） |
| 检索 | keyword 路 ILIKE + 主键回查 + 统计 | dense 路 cosine 相似度 |
| 删除 | **物理 DELETE**（见下） | `delete(point)` |

### 四个关联路径

| 路径 | PG 侧 | Qdrant 侧 |
|------|--------|-----------|
| 写入（导入） | `INSERT` → `flush()` 拿 id | `upsert(id=record.id)` |
| 读取（检索） | keyword 路 ILIKE + dense 路回查文本 + 存在性校验 | `search` 返回 top-K 的 id（dense 路） |
| 更新 | 改字段 + 重 embed（改文本时） | `upsert` 同 id 覆盖向量/payload |
| 删除 | `physical_delete` 真 `DELETE` | `delete(points_selector=[id])` |
| 禁用 | 改 `status` | `set_payload({status})`（dense 路靠 payload 过滤） |

### Knowledge 是物理删除（项目唯一例外）

`BaseModelMixin` 给所有模型注入了 `is_deleted`（Knowledge 也有），但 `KnowledgeRepository` **故意绕过**：`get_active_by_id` 注释「不过滤 is_deleted, 因为知识库使用物理删除」，`physical_delete` 真 `DELETE`。因此 Knowledge 是项目里唯一物理删除的模型，`is_deleted` 恒为 0（从不置 1）。检索侧「禁用」靠 `payload.status`（dense 路）+ `WHERE status=1`（keyword 路 PG），「删除」靠物理删 + Qdrant delete。

### 一致性风险与防御（retrieval_service 必须实现）

1. **删除非事务**：`delete_knowledge` 先 PG commit、后 Qdrant delete，中间崩溃 → PG 已删、Qdrant 残留悬空 point。
2. **id 悬空防御**：dense 路命中某 id，回查 PG 取到 `None`（已物理删除）→ `retrieval_service` **必须过滤 None**，不得让悬空 id 进 context。（keyword 路直接从 PG 查，天然无悬空。）

→ dense 路回查 PG 这步**兼做存在性校验**，天然兜底悬空 point。

## Qdrant collection 最终配置

纯 dense（无 sparse，维持现状）：

```python
{
    "collection_name": "customer_service_knowledge",
    "vectors_config": VectorParams(size=1024, distance=Distance.COSINE),
}
```

检索 payload（每条，6 字段纯元数据）：`{knowledge_id, knowledge_base_id, file_name, business_module, status, uploader}`。原始文本留 PG。关键词检索不经过 Qdrant，由 PG ILIKE + jieba 承担（见决策 3）。

## 新增配置项（`core/config.py`）

| 配置项 | 默认 | 说明 |
|--------|------|------|
| `RAG_DENSE_WEIGHT` | 0.6 | 语义检索（Qdrant dense）权重 |
| `RAG_KEYWORD_WEIGHT` | 0.4 | 关键词检索（PG ILIKE）权重 |
| `RAG_TOP_K` | 3 | 最终返回条数 |
| `RAG_SCORE_THRESHOLD` | 0.4 | 融合分阈值 |
| `RAG_CANDIDATE_LIMIT` | 10 | 每路初始召回数 |

> 注：编排批次 1-A 曾命名 `RAG_SPARSE_WEIGHT`，因弃用 sparse 改名为 `RAG_KEYWORD_WEIGHT`（语义准确）。1-A 须同步修正 `config.py` + `.env.example` + `.env.development`。

## Risks / Trade-offs

- **[风险] jieba 首加载载词典 ~150ms** → 缓解：进程启动时预热（`tokenizer.py` import 时 `jieba.initialize()`），避免首请求卡顿。
- **[风险] min-max 归一化对极小候选集敏感**（某路只命中 1-2 条时归一化失真） → 缓解：决策 4 的边界约定（单命中/全同分记 1.0）+ 单测覆盖；候选数 `RAG_CANDIDATE_LIMIT=10` 已足够大。
- **[风险] keyword 路 OR ILIKE 表扫描** → 678 条 FAQ 足够；万条+需加 GIN/pg_trgm 索引或独立 keywords 列（本期 Non-Goal）。
- **[权衡] keyword 打分用命中 token 比例而非真 BM25 IDF** → 678 条规模够用；损失 IDF 精确加权，换零依赖与简单可控。
- **[权衡] 阈值 0.4 为经验值** → 作为 `settings.RAG_SCORE_THRESHOLD` 暴露，apply 后用 `售后支持FAQ_2.txt` 实测召回效果再调参。
- **[权衡] 不做 rerank** → top3 由融合分定，若实测召回质量不足，后续 change 再叠 bge-reranker。
- **[既有失败边界] 10 个既有失败** → 本 change 不触碰，实现后全量测试须「除这 10 个外全绿」。

## Migration Plan

1. **无 collection 重建**：纯 dense 配置与现状一致，批次 1-B 的 hybrid 改造回退为原始纯 dense。
2. **无 PG schema 变更**：不加 `keywords` 列，无 alembic migration。
3. 首次导入：`POST /knowledge/import` 上传 `售后支持FAQ_2.txt`，consumer 正常写入 PG + Qdrant。
4. 可选运维：`scripts/reindex_qdrant.py`（Qdrant 损坏时从 PG 重建 dense 向量）。
5. 回滚：`git revert` 本 change（qdrant.py 本就没改实质，回退无副作用）。

## Open Questions

- `RAG_SCORE_THRESHOLD=0.4` 是否最优？→ apply 后用 `售后支持FAQ_2.txt` 实测 top3 召回率/准确率再定稿。
- keyword 路 ILIKE 在万条+规模是否需 GIN/keywords 列？→ 本期 Non-Goal，压测后评估。
- 是否需要 rerank？→ 本期 Non-Goal，视实测召回质量在下个 change 决定。
- `recall_count` 回写是否需要异步队列化（高频对话下 PG 写压力）？→ 本期直接异步 update，压测后再评估。
- `keyword_search` 的 PG `LIMIT` 无 `ORDER BY`（code-review 指出，非阻塞）→ 当前 678 条规模不触发；千条+时 Python 层 `命中token数` 打分可能因 PG 截断丢失高匹配记录。后续优化：加 `ORDER BY id` 确定性 / 提高 `RAG_CANDIDATE_LIMIT` / PG 层 `ts_rank` 排序。本期 Non-Goal。
