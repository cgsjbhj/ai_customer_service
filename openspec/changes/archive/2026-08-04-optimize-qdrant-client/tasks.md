## 1. 核心实现

- [x] 1.1 重写 `app/core/qdrant.py`：实现 `QdrantClient` 单例类
  - `__new__` + `threading.Lock` 控制单例
  - `_init_client()` 含 `asyncio.Lock` + 指数退避重试（5 次，2s→32s）
  - `_ensure_collection()` 只吞并发创建冲突
  - `_reconnect_decorator` 操作级重连（3 次，间隔 3s）
  - 封装方法签名与 `AsyncQdrantClient` 一致：`upsert` / `delete` / `query_points` / `count` / `set_payload`
  - 保留 `get_qdrant_client()` 入口函数（签名不变，返回 `QdrantClient`）
  - 保留 `reset_qdrant_client_for_test()` 测试辅助

## 2. 确认业务调用方兼容

- [x] 2.1 确认 `app/services/knowledge_service.py` 无需改动
- [x] 2.2 确认 `app/services/retrieval_service.py` 同上
- [x] 2.3 确认 `scripts/reindex_qdrant.py` 同上

## 3. 测试适配

- [x] 3.1 重写 `tests/unit/test_qdrant.py`：适配 `QdrantClient` 类
- [x] 3.2 确认 `tests/unit/test_knowledge_service.py` mock 目标兼容
- [x] 3.3 确认 `tests/unit/test_retrieval_service.py` 同上

## 4. 验证

- [x] 4.1 运行全量 pytest 确认全部通过（582 passed, 1 failed 为已有 `test_roles.py` 问题，非本次变更引入）
- [x] 4.2 检查覆盖率 ≥ 70%（73.85%）
