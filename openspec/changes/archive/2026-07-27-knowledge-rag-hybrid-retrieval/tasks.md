# Implementation Tasks

> 方案（见 design.md）：Qdrant 纯 dense 语义路（0.6）+ PG jieba 词级 ILIKE 关键词路（0.4），自实现加权融合 + 阈值 0.4 + top3。
> 弃用 Qdrant sparse/on_payload（决策 2 实测 1.18 检索端不可用）。
> 编排批次 1 状态：1-A 需改名修正 / 1-B 需回退 sparse / 1-C 已完成 ✓。
> 归档核对（2026-07-27）：代码主体已在 commit 2535782 实现并提交，单测/集成测试通过（355 passed），678 条 FAQ E2E 导入验证。仅 10.3 真实对话召回质量验证受 `Conversation.messages_json` JSON mutability 预存 bug 阻塞，另开 change 修复后补验证。

## 1. 配置与依赖

- [x] 1.1 `backend/pyproject.toml` 新增 `jieba>=0.42.1`，`uv sync` 安装（1-A 已完成）
- [x] 1.2 `backend/app/core/config.py`：**改名** `RAG_SPARSE_WEIGHT` → `RAG_KEYWORD_WEIGHT`（语义准确，因弃用 sparse）；`RAG_DENSE_WEIGHT=0.6` / `RAG_KEYWORD_WEIGHT=0.4` / `RAG_TOP_K=3` / `RAG_SCORE_THRESHOLD=0.4` / `RAG_CANDIDATE_LIMIT=10`（1-A 已加，仅需改名 SPARSE→KEYWORD）
- [x] 1.3 `backend/.env.example` / `.env.development`：同步改名 `RAG_SPARSE_WEIGHT` → `RAG_KEYWORD_WEIGHT`

## 2. 分词器（新增 `backend/app/services/tokenizer.py`）

- [x] 2.1 新建 `tokenizer.py`，实现 `tokenize(text: str) -> List[str]`：jieba 精确模式分词，**过滤单字/空白**（`len(w) > 1`）；模块 import 时 `jieba.initialize()` 预热（避免首请求卡顿）
- [x] 2.2 单测 `tests/unit/test_tokenizer.py`：中文业务术语（"采购入库单据"→含"采购"/"入库"/"单据"）、空串、纯英文、含标点、单字过滤

## 3. Qdrant collection（回退 1-B 的 hybrid 改造）

- [x] 3.1 `core/qdrant.py`：**回退**为原始纯 dense `_ensure_collection`（单 `VectorParams(size=1024, distance=COSINE)`），删除 1-B 引入的 sparse/hybrid 重建逻辑
- [x] 3.2 删除 1-B 新增的 `SparseVectorParams` / `Modifier` 等 import；保留单例（async-refactor 后改为 `AsyncQdrantClient` 惰性单例）
- [x] 3.3 `tests/unit/test_qdrant_collection.py`：改为校验纯 dense 配置（或删除，因为纯 dense 是原始状态，无新逻辑可测）—— 由 `tests/unit/test_qdrant.py`（async-refactor 新增）覆盖单例/惰性初始化

## 4. 导入侧 payload（**不改**，决策 5）

- [x] 4.1 `execute_import` upsert payload 维持现有 6 字段（`knowledge_id`/`knowledge_base_id`/`file_name`/`business_module`/`status`/`uploader`），**不**加 `keywords`，文本不入 payload —— 确认 1-B 未误改 `knowledge_service.py`（1-B 只改了 qdrant.py，应无影响，需复核）
- [x] 4.2 `update_knowledge` 同理不改 payload 结构
- [x] 4.3 若有 `test_knowledge_service.py` 单测，断言 payload 6 字段（N/A：项目无 `test_knowledge_service.py`，条件性任务前提不成立）

## 5. 检索 service（新增 `backend/app/services/retrieval_service.py`）

- [x] 5.1 实现 `hybrid_search(query: str, knowledge_base_id: Optional[str] = None) -> List[Dict]`：
  - dense 路：`embed_text(query)` → `qdrant_client.search(collection, query_vector=vec, limit=RAG_CANDIDATE_LIMIT, query_filter=Filter(status==1))`
  - keyword 路：调 `keyword_search(query, RAG_CANDIDATE_LIMIT)`
  - 调 `fuse(dense_hits, keyword_hits)` → top3 的 id 列表
  - dense 路用 `KnowledgeRepository.batch_get_active_by_ids(ids)` 回查 question/answer，**过滤 None**（悬空 point）→ 拼 context
  - 异步回写 `recall_count`（try/except 不阻塞）
- [x] 5.2 实现 `fuse(dense_hits, keyword_hits) -> List[(id, score)]`：`_minmax_normalize` 各路 + 加权 `0.6/0.4` + 阈值 `RAG_SCORE_THRESHOLD` 过滤 + `RAG_TOP_K` 截断。边界：单命中 / 全同分（`max==min`）记 1.0，空列表返回空
- [x] 5.3 实现 `keyword_search(query: str, limit: int) -> List[(Knowledge, score)]`：`tokenize(query)` → 构造 PG OR ILIKE（每个 token 对 `question` + `original_text`）→ `WHERE status=1` → 打分 `命中 token 数 / query token 数` → 取 top `limit`。token 为空则返回空
- [x] 5.4 单测 `tests/unit/test_retrieval_service.py` 覆盖：
  - `fuse`：两路命中 id 部分重叠→加权正确；单路 1 条→归一化 1.0；全同分→1.0 不除零；阈值过滤；topK 截断
  - `keyword_search`：mock PG session，校验 OR ILIKE SQL 构造、命中打分、空 token 返回空
  - `hybrid_search`：mock Qdrant + PG，端到端融合 + 悬空 None 过滤
  - `dense_search`：真实调用 `AsyncQdrantClient.query_points`（堵 mock 盲区，async-refactor 补充）

## 6. Agent graph 改造（`backend/app/agents/customer_service/`）

- [x] 6.1 `state.py`：`CustomerServiceState` 新增 `retrieved_context: List[Dict[str, str]]`（普通覆盖 reducer）
- [x] 6.2 `nodes.py` 新增 `retrieve_node(state)`：取末条 `HumanMessage.content` → `retrieval_service.hybrid_search` → 返回 `{"retrieved_context": [...]}`；异常 try/except 记日志、返回空 context
- [x] 6.3 `nodes.py` 把 `llm_call_node` 改名 `generate_node`：注入【知识库】context（top3 Q/A）到 system prompt；context 空时切「未收录」降级提示
- [x] 6.4 `graph.py`：边 `START→entry→retrieve→generate→END`
- [x] 6.5 `retrieve_node` 命中后调 `KnowledgeRepository.increment_recall(ids)`，失败仅日志
- [x] 6.6 `KnowledgeRepository` 新增 `batch_get_active_by_ids` + `increment_recall`（1-C 已完成 ✓，不过滤 is_deleted 对齐物理删除约定）

## 7. 迁移脚本（可选运维，新增 `backend/scripts/reindex_qdrant.py`）

- [x] 7.1 从 PG 读全量 `Knowledge(status=1, is_deleted=0)` → 批量 `embed_texts` → upsert（payload 6 字段 + dense）到 collection；幂等可重跑
- [x] 7.2 结束打印 `PG 行数 vs Qdrant 点数` 一致性校验

## 8. 集成测试（`backend/tests/integration/test_knowledge_rag.py`）

- [x] 8.1 fixture：导入 3-5 条 FAQ（mock Qdrant 或 test collection 隔离）
- [x] 8.2 端到端：query 命中 → Agent 回答含知识库内容；query 未命中 → 「暂未收录」降级话术
- [x] 8.3 检索参数从 `settings` 注入（覆盖权重/阈值）

## 9. 质量检查与回归

- [x] 9.1 `cd backend && ruff format` 新增/改动文件
- [x] 9.2 `cd backend && ruff check`（All checks passed）
- [x] 9.3 `cd backend && .venv/bin/python -m pytest`：本次新增全绿（355 passed；既有 13 个失败为 knowledge 契约/wecom 污染/测试库未隔离，非本 change 引入，归入「对齐到已知 200」），覆盖率 ≥ 70%（实测 76%）
- [x] 9.4 单独跑新测试：`pytest tests/unit/test_retrieval_service.py tests/unit/test_tokenizer.py tests/integration/test_knowledge_rag.py -v`

## 10. 实测验证与归档准备

- [x] 10.1 启动后端 + 消费者，`POST /knowledge/import` 上传项目根目录 `售后支持FAQ_2.txt`，确认 consumer 日志 success≈678 —— **E2E 通过：678 条全入库，无 batch error**
- [x] 10.2 校验 Qdrant 点数 ≈ PG `Knowledge(status=1)` 行数
- [ ] 10.3 用 5-10 个真实 FAQ 问题对话验证 top3 召回质量，回填 design.md Open Questions（阈值 0.4 是否需调）—— **受 `Conversation.messages_json` JSON mutability 预存 bug 阻塞**：answer 补全后 `db.commit()` 不持久化（`Column(JSON)` 无 `MutableJSON`，浅拷贝赋值不触发 `is_modified`），无法端到端验证对话召回质量。根因经 `flag_modified` 验证有效，**另开 change** 修复后补此项验证
- [x] 10.4 全部通过后提示用户执行 `/opsx:archive`
