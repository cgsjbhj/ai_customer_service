## Why

知识库的「导入半链路」（上传 → FAQ 感知切分 → 向量化 → Qdrant 存储）已在 `2026-07-14-knowledge-base` 与 `2026-07-19-faq-aware-txt-splitting` 两个 change 中完成并验证（示例文件 `售后支持FAQ_2.txt` 678 个 FAQ 对 1:1 切分，`question`/`answer` 填充率 100%）。但「检索 + 生成半链路」完全缺失：

1. **智能客服 Agent 没有检索节点** —— 当前 `customer_service` graph 为 `START → entry → llm_call → END`，DeepSeek 裸答，完全不触碰知识库。
2. **没有检索 service** —— 不存在任何 `retrieval_service`，用户提问无法命中已导入的 FAQ。
3. **Qdrant collection 只有 dense 向量** —— `core/qdrant.py` 仅配置 `COSINE` dense，无 sparse 索引，无法做关键词检索；且 payload 只存元数据（`knowledge_id` 等），未存文本，检索后需回查 PG 才能拿到 `question`/`answer`。

结果是：知识库数据已落库却无法被客服 Agent 使用，RAG 闭环未合上。本 change 补齐检索与生成链路，让 Agent「先混合检索知识库，再增强生成」。

## What Changes

- **新增检索 service** `app/services/retrieval_service.py`：对用户 query 同时执行 Qdrant dense（语义）+ sparse（关键词 BM25）检索，**自实现加权融合**（dense 权重 0.6、sparse 权重 0.4），min-max 归一化后过滤 `score < 0.4`，取 **top3**。
- **关键词分词采用 jieba 预分词**：导入与检索时先用 jieba 分词，再喂给 Qdrant 内置 BM25（`on_payload: true` + `modifier: IDF`），克服默认单字分词精度不足。
- **Qdrant collection 升级为 hybrid**：dense + sparse 双向量配置；payload 仅新增 `keywords`（jieba 分词后空格拼接，BM25 文本源），原始文本（question/answer/original_text）不入 payload，检索后用共享主键 id 回查 PG。**现有 collection 删除重建 + FAQ 重新导入**（用户已决策）。
- **Agent graph 改造**为 `START → entry → retrieve → generate → END`：新增 `retrieve` 节点调 `retrieval_service`，原 `llm_call` 改名 `generate` 并把检索到的 context 注入 system prompt（含「知识库无相关内容则如实告知」降级指令）。`CustomerServiceState` 增加 `retrieved_context` 字段。
- **召回统计回写**：检索命中的知识记录 `recall_count += 1`（PG），为后续热度排序留口子（本期不做排序加权）。

检索参数（语义 0.6 / 关键词 0.4 / top3 / score 阈值 0.4）全部走 `settings` 配置项，不硬编码。

## Capabilities

### New Capabilities

- `knowledge-rag-retrieval`：智能客服 Agent 的 RAG 检索增强生成能力 —— 混合检索（语义 + 关键词加权融合）+ 生成节点注入 + 空检索降级。

### Modified Capabilities

- `knowledge-base`：「向量化存储」需求扩展 —— Qdrant 写入从「仅 dense + 元数据 payload」升级为「dense + sparse + 含文本 payload」，collection 配置与导入 service 的 upsert 逻辑随之变更。

## Impact

- **代码（后端）**：
  - 新增 `backend/app/services/retrieval_service.py`（核心混合检索 + 加权融合）。
  - 改 `backend/app/core/qdrant.py`（collection 重建逻辑：dense + sparse config）。
  - 改 `backend/app/services/knowledge_service.py`（upsert payload 仅补 `keywords`；新增 jieba 分词；文本不入 payload）。
  - 改 `backend/app/core/config.py`（检索参数配置项）。
  - 改 `backend/app/agents/customer_service/{state,graph,nodes}.py`（新增 retrieve 节点、改 generate prompt）。
  - 新增 `backend/app/services/tokenizer.py`（jieba 分词封装，导入与检索共用）。
- **代码（前端）**：无（RAG 完全是后端 Agent 内部能力，对话接口契约不变）。
- **依赖**：新增 `jieba`（pypi，纯 Python，无系统依赖）。
- **数据**：**BREAKING** —— 现有 Qdrant collection `customer_service_knowledge` 删除重建，已导入知识需重新走 `POST /knowledge/import` 导入。提供一次性迁移脚本。
- **测试**：新增 `tests/unit/test_retrieval_service.py`（融合算法单测）+ `tests/unit/test_tokenizer.py` + `tests/integration/test_knowledge_rag.py`（端到端检索→生成）。
- **既有测试边界**：本仓库当前有 10 个既有失败（2×knowledge 端点契约 422 + 8×wecom 测试库数据污染），已在 `2026-07-19-faq-aware-txt-splitting` 中确证为既有、非本次引入。本 change **不顺带修复**（用户决策另开 change 修），实现完成后全量测试须保持「除这 10 个既有失败外全绿」。
