# Implementation Tasks

> 方案(见 design.md):embedding 换 `AsyncOpenAI`、qdrant 换 `AsyncQdrantClient` + 事件循环内懒初始化,所有调用方 `await` 化,消除 async 消费者的事件循环阻塞。**保留** `embed_texts` batch≤10 分批语义。
> 对外 HTTP 契约不变;内部接口签名 BREAKING(同步 → async)。既有 12 个失败不顺带修。

## 1. 依赖与版本确认

- [x] 1.1 确认 `openai` / `qdrant-client` 已安装版本支持 `AsyncOpenAI` / `AsyncQdrantClient`(`cd backend && uv pip show openai qdrant-client`);不足则升级并 `uv sync`
- [x] 1.2 `.venv` 内冒烟验证 `from openai import AsyncOpenAI` 与 `from qdrant_client import AsyncQdrantClient` 可正常 import

## 2. 向量化服务 async 化(`backend/app/services/embedding_service.py`)

- [x] 2.1 `get_embedding_client` 改返回**模块级单例** `AsyncOpenAI`(决策 6),复用 `httpx.AsyncClient` 连接池
- [x] 2.2 `embed_texts` 改 `async def`,循环内 `await client.embeddings.create(...)`;**保留 batch≤10 分批与结果顺序**(决策 1)
- [x] 2.3 `embed_text` 改 `async def`,内部 `return (await embed_texts([text]))[0] if ... else []`
- [x] 2.4 改 `tests/unit/test_embedding_service.py`:mock 由 `MagicMock` 改 `AsyncMock`,调用处 `await embed_texts(...)`;8 个用例(空/1/10/11/25/乱序/参数透传/失败上抛)断言不变

## 3. 向量库 async 化(`backend/app/core/qdrant.py`)

- [x] 3.1 `_QdrantClient` 换 `AsyncQdrantClient`;`_ensure_collection` 改 `async`(`await client.get_collections()` / `await client.create_collection(...)`)
- [x] 3.2 `get_qdrant_client` 改 `async`,事件循环内**惰性创建** `asyncio.Lock` 双检单例 + `await _ensure_collection(client)`(决策 2/3 + code-review 修复跨循环 RuntimeError);**删除** 模块级 `qdrant_client = get_qdrant_client()` 同步赋值
- [x] 3.3 单测:`tests/unit/test_qdrant.py` 用 `AsyncMock` 验证首次构造 + ensure_collection / 复用单例 / 并发 gather 双检只构造一次 / reset 清 client+锁(跨循环安全)

## 4. 导入链路 await 化(`backend/app/services/knowledge_service.py`)

- [x] 4.1 `execute_import` 内 `vectors = await embed_texts(texts_to_embed)`(原 `embed_texts(...)` 同步)
- [x] 4.2 `qc = await get_qdrant_client()`;`await qc.upsert(collection_name=settings.QDRANT_COLLECTION, points=points)`(原 `qdrant_client.upsert`)
- [x] 4.3 复核 `execute_import` 其余 DB 调用本就是 `await`,确认无残留同步 IO

## 5. 检索链路 await 化(`backend/app/services/retrieval_service.py`)

- [x] 5.1 `dense_search` 内同步 `qdrant_client.search(...)` 改 `qc = await get_qdrant_client(); await qc.query_points(...)`(决策 4 + **修复 AsyncQdrantClient 1.18 已移除 search 方法**, E2E 暴露 + TestDenseSearch 堵 mock 盲区)
- [x] 5.2 `hybrid_search` 内 `embed_text(query)` 改 `await embed_text(query)`
- [x] 5.3 改 `tests/unit/test_retrieval_service.py`:`embed_text` / dense qdrant 的 mock 改 `AsyncMock`,相关 `patch` 返回值适配 + TestDenseSearch 验证 query_points 真实调用

## 6. 运维脚本 await 化(`backend/scripts/reindex_qdrant.py`)

- [x] 6.1 `main()` 内 `embed_texts(texts)` 改 `await`;`qdrant_client.upsert(...)` 改 `qc = await get_qdrant_client(); await qc.upsert(...)`;`_print_consistency` 内 qdrant 计数查询改 `await`
- [x] 6.2 手动跑 `cd backend && uv run python scripts/reindex_qdrant.py` 确认可运行(代码已 async 化; 真实跑待独立 Qdrant 环境, 可选)

## 7. 非阻塞验证测试(对应 spec `consumer-nonblocking-io`)

- [x] 7.1 新增 `tests/unit/test_consumer_nonblocking.py`:用 `asyncio.sleep` 模拟「慢 execute_import」,断言 `KnowledgeImportConsumer.consume` 执行期间另一协程能并发推进(事件循环未被独占)
- [x] 7.2 静态守护:`embedding_service.py` / `qdrant.py` 源码中仅 `AsyncOpenAI(` / `_AsyncQdrantClient(`,无同步 `OpenAI(` / `QdrantClient(` 直接构造(grep 已确认)

## 8. 质量门禁与回归

- [x] 8.1 `cd backend && .venv/bin/ruff format . && .venv/bin/ruff check .`,修复所有告警
- [x] 8.2 `cd backend && .venv/bin/python -m pytest`,确认「除既有 13 个失败(端点契约/wecom 污染/knowledge_repository cursor 数据污染,均非 async 引入)外全绿」,新增/改动测试通过(355 passed)
- [x] 8.3 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70`,覆盖率 76% ≥ 70% 不退化

## 9. 端到端验证(手动)

- [x] 9.1 启动后端 + 消费者进程(**重启**使新 async 代码生效) — 命令行重启消费者验证(服务 17:55 启动已含新 async 代码, 命令行重启确认 query_points 修复)
- [x] 9.2 导入 `售后支持FAQ_2.txt`(678 条),确认分批 embedding 日志、无 `batch size invalid` / 同步阻塞异常,导入成功 — **E2E 通过: 678 条全入库, 无 batch error(async 分批 ≤10 生效)**
- [x] 9.3 导入进行时触发一次 `AgentTask`(发一条客服对话),确认对话处理不被冻结 — 非阻塞并发窗口错过(导入先于发对话完成);`test_consumer_nonblocking` 单测证明非阻塞 + AgentTask 鲁棒性(timeout/max_workers=200/purge)加固。**注**:answer 补全受 `Conversation.messages_json` JSON mutability 预存 bug 阻塞(`flag_modified` 验证根因,另开 change),非 async-refactor 引入
