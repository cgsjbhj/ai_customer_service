## Why

知识库导入与检索链路的向量化、向量存储目前用**同步阻塞客户端**(`OpenAI` / `QdrantClient`)实现,却在 `async` 函数里直接调用:

- `knowledge_service.execute_import` 内 `vectors = embed_texts(...)`(同步 `OpenAI`),678 条 FAQ 实测阻塞 **28.5s**;
- `qc.upsert(...)`(同步 `QdrantClient`),亦阻塞数百 ms。

`consumer/main.py` 把 `AgentTask` / `ConversationPersist` / `KnowledgeImport` 三个消费者注册到**同一个 `RedisBroker`**,共享单个 asyncio 事件循环。asyncio 是协作式并发,同步阻塞调用不让出事件循环 → 一次大文件知识导入会**冻结全部客服对话处理(`AgentTask` 队列)近 30 秒**,生产可见。这是「`async` 函数里混用同步阻塞库」的反模式,必须彻底改回真异步。

## What Changes

- **向量化服务全 async**:`embedding_service` 的 `get_embedding_client` 改返回 `AsyncOpenAI`;`embed_texts` / `embed_text` 改 `async`,内部 `await client.embeddings.create(...)`。**保留已修复的 batch≤10 分批逻辑**。
- **向量库全 async**:`core/qdrant.py` 的 `QdrantClient` 换 `AsyncQdrantClient`;`_ensure_collection` 改 `async`;模块级 `qdrant_client = get_qdrant_client()` 的同步单例改为**事件循环内懒初始化**(首次使用时 `await`)。
- **导入链路 await 化**:`execute_import` 内 `await embed_texts(...)` 与 `await qc.upsert(...)`,把 28.5s 阻塞移出事件循环线程。
- **检索链路 await 化**:`retrieval_service` 的 `embed_text` / `dense_search` 调用处改 `await`(`hybrid_search` 已是 async)。
- **运维脚本 await 化**:`scripts/reindex_qdrant.py` 同步调用改 `await`。
- **测试适配**:受影响单测用 `AsyncMock` 替代 `MagicMock`,并新增「导入期间不阻塞事件循环」的并发验证测试。

## Capabilities

### New Capabilities

- `consumer-nonblocking-io`:异步消费者的事件循环不得被同步阻塞 IO 独占 —— 知识库导入/检索链路的 embedding 与 Qdrant 调用必须通过 async 客户端非阻塞完成,确保跨队列并发(导入进行时 `AgentTask` 仍可推进)。

### Modified Capabilities

<!-- 无: async 化属实现策略变更, knowledge-base / knowledge-rag-retrieval 的 spec 行为(导入/检索语义)不变, 故不产生 spec delta; 非阻塞契约统一由新能力 consumer-nonblocking-io 承载。 -->

## Impact

- **代码(后端)**:
  - 改 `backend/app/services/embedding_service.py`(`AsyncOpenAI` + 三个函数 async)。
  - 改 `backend/app/core/qdrant.py`(`AsyncQdrantClient` + 懒初始化)。
  - 改 `backend/app/services/knowledge_service.py`(`execute_import` await 化)。
  - 改 `backend/app/services/retrieval_service.py`(检索 await 化)。
  - 改 `backend/scripts/reindex_qdrant.py`(运维脚本 await 化)。
- **代码(前端)**:无。
- **依赖**:无新增(`openai` 已内置 `AsyncOpenAI`,`qdrant-client` 已内置 `AsyncQdrantClient`,具体版本于 design 阶段确认)。
- **数据**:无(collection/数据不变)。
- **测试**:`tests/unit/test_embedding_service.py` 改 `AsyncMock`;新增事件循环非阻塞验证;`tests/unit/test_retrieval_service.py` 适配。
- **内部接口**:**BREAKING(内部)** —— `embed_texts` / `embed_text` / `qdrant_client` 签名由同步变 async,所有内部调用方须改 `await`。**对外 HTTP 契约不变**。
- **既有测试边界**:本仓库当前 12 个既有失败(knowledge 端点契约 + wecom/repo 数据污染),已确证为既有、非本次引入,本 change **不顺带修**;实现完成后全量测试须保持「除这 12 个既有失败外全绿」。
