## Context

知识库导入与检索链路目前用同步阻塞客户端实现,却在 async 函数里直接调用:

- `embedding_service.embed_texts` / `embed_text`:基于同步 `openai.OpenAI`,`client.embeddings.create(...)` 阻塞当前线程直至 HTTP 响应返回。678 条 FAQ 分 68 批,实测 **28.5s**。
- `core/qdrant.py`:`QdrantClient`(同步),`_ensure_collection` 与 `upsert` 均阻塞。

而 `consumer/main.py:build_app` 把 `AgentTaskConsumer` / `ConversationPersistenceConsumer` / `KnowledgeImportConsumer` 注册到**同一个 `RedisBroker`**,`asyncio.run(app.run())` 起单个事件循环跑全部订阅。asyncio 是协作式并发:协程只在 `await` 处让出,同步阻塞调用不让出 → 独占事件循环 → 知识导入 28.5s 内 `AgentTask`(客服对话)等其他队列全部冻结。

`embed_texts` / `embed_text` / `qdrant_client` 的调用方:`knowledge_service.execute_import`、`retrieval_service`(query 向量化 + dense 检索)、`scripts/reindex_qdrant.py`(运维重建)。

## Goals / Non-Goals

**Goals**

- `embedding_service` 与 `core/qdrant.py` 全面改用 async 客户端(`AsyncOpenAI` / `AsyncQdrantClient`),事件循环线程内不再有同步阻塞 IO。
- `execute_import` / `retrieval_service` / `reindex_qdrant.py` 所有调用方 `await` 化。
- 跨队列并发可验证:知识导入进行时,`AgentTask` 能在同事件循环内推进。
- 保留已修复的 `embed_texts` batch≤10 分批语义与结果顺序。
- 对外 HTTP 契约(`POST /knowledge/import` 等)不变。

**Non-Goals**

- 不改 RAG 混合检索算法/权重/阈值(另一 change 的范围)。
- 不拆分消费者进程(架构层改动,单独评估;本 change 通过 async 化在单进程内消除阻塞)。
- 不改前端。
- 不对 `embed_texts` 的 68 批做 `asyncio.gather` 并发(总耗时 28.5s 不变,但已不阻塞;并发批次留作后续优化)。
- 不顺带修既有 12 个失败测试。

## Decisions

### 决策 1:向量化用 `AsyncOpenAI`,而非 `asyncio.to_thread` 包同步客户端

**选 `AsyncOpenAI`(本 change)。** 备选:
- `asyncio.to_thread(embed_texts, ...)`:改动最小,但每次调用占一个线程,且同步客户端连接池在多线程下需额外同步;治标不治本(仍是「同步库+线程」而非原生异步)。
- 拆独立进程隔离 `KnowledgeImportConsumer`:彻底,但部署/运维复杂度上升,与「单进程多队列」现状偏离大。

`AsyncOpenAI` 原生基于 `httpx.AsyncClient`,连接池由 async 客户端管理,无线程/GIL 顾虑,是 async 函数里调用 OpenAI 兼容 API 的标准方式。

### 决策 2:向量库用 `AsyncQdrantClient`,模块级单例改事件循环内懒初始化

`AsyncQdrantClient` 的所有方法(`get_collections` / `create_collection` / `upsert` / `query_points`)均为协程。现状 `qdrant_client = get_qdrant_client()`(模块级同步构造 + 同步 `_ensure_collection`)无法在 import 期 `await`。

方案:`get_qdrant_client` 改 `async`,内部 `asyncio.Lock` 保护单例构造 + `await _ensure_collection(client)`。调用方首次使用时 `qc = await get_qdrant_client()`。**不在模块级构造**,避免 import 期触发网络。

### 决策 3:单例懒初始化的并发安全

多协程同时首次 `await get_qdrant_client()` 可能并发构造。用模块级 `asyncio.Lock` 双检:首个协程构造 + ensure_collection,其余等待并复用。`functools.lru_cache` 不适用(async 函数)。

### 决策 4:`retrieval_service` 的 `dense_search` 适配

`dense_search` 现用同步 `qdrant_client.search(...)`,改 `await async_client.search(...)`(或 `query_points`)。`hybrid_search` 已 async,内部 `await embed_text(...)` 与 `await dense_search(...)` 即可。

### 决策 5:`reindex_qdrant.py` 运维脚本

脚本 `main()` 已是 `async`,内部 `embed_texts` 与 `qdrant_client.upsert` 直接改 `await`。`_BATCH_SIZE=100` 经 `embed_texts` 内部再分 10 一批,语义不变。

### 决策 6:`AsyncOpenAI` 客户端单例

`get_embedding_client` 改返回模块级单例 `AsyncOpenAI`(而非每次新建),复用连接池。`AsyncOpenAI` 内部持有 `httpx.AsyncClient`,进程内单例最佳。

## Risks / Trade-offs

- **[内部接口 BREAKING]** `embed_texts` / `embed_text` / `get_qdrant_client` 签名由同步变 async → 所有调用方必须改 `await`。→ Mitigation:tasks 清单逐文件覆盖;测试同步改 `AsyncMock`;受影响面已在 proposal Impact 列明。
- **[懒初始化并发竞争]** 多协程同时首次触发 `get_qdrant_client` → Mitigation:`asyncio.Lock` 双检(决策 3)。
- **[总耗时不变]** 678 条仍需约 28.5s(68 批串行)→ Mitigation:本期可接受(导入低频);并发批次为后续优化(Non-Goal)。本 change 的收益是「不阻塞事件循环」,非「加速导入」。
- **[AsyncQdrantClient API 差异]** 个别方法签名与同步版略有不同 → Mitigation:实现时核对 `qdrant-client` 版本的 async API,tasks 含验证步骤。

## Migration Plan

- **无数据迁移**:collection / PG 数据不变。
- **部署**:重新部署后端 + 重启消费者进程(`FastStream: consumer` 调试配置),新 async 代码生效。
- **回滚**:`git revert` 即可,无副作用数据。
- **验证**:重启后导入 `售后支持FAQ_2.txt`(678 条),观察导入期间 `AgentTask` 队列可处理(单测覆盖 + 手动确认)。
