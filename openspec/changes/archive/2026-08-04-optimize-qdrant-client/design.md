## Context

当前 `app/core/qdrant.py` 使用模块级变量 + 双检锁（DCL）管理 `AsyncQdrantClient` 单例，与项目内 `RedisClient`（`app/core/redis.py`）的封装式单例类模式不一致。`_ensure_collection` 中 `except UnexpectedResponse: pass` 会静默吞掉初始化失败，导致半初始化单例被固化。

项目标准参考：`RedisClient` 使用 `__new__` + `threading.Lock` 控制实例唯一性，`asyncio.Lock` 保护网络 I/O 初始化，操作级用装饰器 `_async_reconnect_decorator` 实现自动重连。

## Goals / Non-Goals

**Goals:**
- 初始化失败时自动重试（指数退避），不固化半初始化状态
- 参考 `RedisClient` 设计，将 Qdrant 操作封装到单例类中
- 操作级自动重连（Qdrant 运行时崩溃/重启后恢复）
- 同步锁 + 异步锁分工明确：同步锁保护内存状态，异步锁保护网络 I/O

**Non-Goals:**
- 不修改 Qdrant 的 collection schema 或向量参数
- 不改变 `get_qdrant_client()` 的函数签名
- 不涉及 Qdrant 版本升级或部署配置变更
- 不新增 Qdrant 操作类型（如 batch search、recommend 等）

## Decisions

### Decision 1: `__new__` + `threading.Lock` 控制单例

选择 `RedisClient` 同款模式：`__new__` 中 `threading.Lock` 保护 `_instance` 赋值。

- 理由：`__new__` 是同步方法，锁只持有微秒级（一次 dict 查插），不会阻塞事件循环
- 替代方案：纯 `asyncio.Lock` — 但 `__new__` 不能是 async，且不需要

### Decision 2: `asyncio.Lock` 保护初始化网络 I/O

`_init_client()` 中用 `asyncio.Lock` 保护连接创建 + collection 校验。

- 理由：初始化涉及网络 I/O（`get_collections()` / `create_collection()`），不能用线程锁阻塞事件循环
- 双检：持锁后再检查 `self._client is not None`，避免并发重复初始化

### Decision 3: 指数退避重试（5 次）

初始化失败时在锁内重试，延迟：2s → 4s → 8s → 16s → 32s（总计 ~62s 窗口）。

- 理由：Qdrant Pod 的 `readinessProbe` 含 `initialDelaySeconds: 10`，加上容器启动时间，通常在 15-25s 内 Ready
- 替代方案：无限重试 — 但可能导致 Pod 在 Qdrant 永久不可用时一直卡在启动阶段

### Decision 4: 操作级 `_reconnect_decorator`

参考 `RedisClient._async_reconnect_decorator`，对每个 Qdrant 操作方法包装重连逻辑。

- 检测 `ConnectionError` / `TimeoutError` 时重置 `self._client = None`，下次调用触发 `_init_client()` 重建
- 与 Redis 装饰器的区别：Qdrant 的连接状态更难检测（gRPC/REST 混合），所以 `ping` 改为尝试 `get_collections()` 或捕获操作异常后重建

### Decision 5: `_ensure_collection` 不吞异常

移除 `except UnexpectedResponse: pass`，改为只捕获 `create_collection` 时的并发冲突（collection 已存在），其他异常全部透传。

- 理由：`get_collections()` 失败意味着 Qdrant 不可达，不应该静默忽略

## Risks / Trade-offs

- [风险] 重试期间事件循环被阻塞 → 缓解：重试在 `asyncio.Lock` 内，只阻塞并发调用同一个 `_init_client()` 的协程，不阻塞其他业务协程
- [风险] 5 次重试仍失败，Pod 启动后 Qdrant 操作报错 → 缓解：日志明确记录每次重试，运维可据此排查 Qdrant 是否健康
- [风险] `_reconnect_decorator` 对 Qdrant 异常的覆盖面不足 → 缓解：初始版本覆盖 `httpx.ConnectError` / `httpx.TimeoutException` / `UnexpectedResponse`（5xx），后续线上观察补充
