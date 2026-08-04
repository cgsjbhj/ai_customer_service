## Why

当前 Qdrant 客户端存在两个问题：初始化时 Qdrant 不可达（K8s 启动竞态）会导致单例被设为半初始化状态，后续所有操作永久失败，只能手动重启 Pod 恢复；`_ensure_collection` 静默吞掉连接异常，掩盖了真实的初始化失败。此外，客户端直接暴露裸 `AsyncQdrantClient`，缺乏统一的重连和错误处理封装，与项目中 `RedisClient` 的单例封装模式不一致。

## What Changes

- 参考 `RedisClient` 模式，重构为 `QdrantClient` 单例类，封装 `upsert` / `delete` / `query_points` / `count` 等常用操作
- 初始化添加指数退避重试（5 次，2s→4s→8s→16s→32s），覆盖 Qdrant Pod 约 25s 的 Ready 窗口
- 操作级自动重连装饰器（Qdrant 运行中重启时自动恢复）
- `ensure_collection` 不再吞异常，失败直接抛出，由调用方的重试逻辑处理
- 同步代码用 `threading.Lock` 保护单例内存状态，异步 I/O 用 `asyncio.Lock` 保护临界区

## Capabilities

### New Capabilities

- `qdrant-client`: Qdrant 客户端单例封装，含初始化重试、操作级重连、collection 生命周期管理

### Modified Capabilities

<!-- 现有 spec 不涉及 Qdrant 客户端初始化行为的规格约束，无需修改 -->

## Impact

- `app/core/qdrant.py` — 重写为核心文件
- `app/services/knowledge_service.py` — 无需改动（`get_qdrant_client()` 签名不变，封装方法替代裸 API 调用需少量适配）
- `app/services/retrieval_service.py` — 同上
- `scripts/reindex_qdrant.py` — 同上
- `tests/unit/test_qdrant.py` — 适配新的 `QdrantClient` 类
- `tests/unit/test_knowledge_service.py` / `tests/unit/test_retrieval_service.py` — mock 目标从 `AsyncQdrantClient` 调整为 `QdrantClient`
