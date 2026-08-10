## ADDED Requirements

### Requirement: QdrantClient 单例封装
系统 SHALL 提供 `QdrantClient` 单例类，封装 `AsyncQdrantClient` 的常用操作，接口风格与 `RedisClient` 一致。

- `__new__` 使用 `threading.Lock` 保证进程内唯一实例
- 实例属性 `_initialized` 防止 `__init__` 重复执行

#### Scenario: 多次获取返回同一实例
- **WHEN** 多次调用 `QdrantClient()` 构造
- **THEN** 每次返回相同的实例对象

### Requirement: 初始化指数退避重试
`_init_client()` 初始化 Qdrant 连接时，失败 MUST 自动重试，最多 5 次，延迟分别为 2s、4s、8s、16s、32s。

- 重试在 `asyncio.Lock` 内执行，不阻塞其他协程
- 每次重试前记录 warning 日志
- 5 次全部失败后抛出最后一次异常，`_client` 保持 `None`，下次调用可重新初始化

#### Scenario: Qdrant 首次不可达后恢复
- **WHEN** `_init_client()` 前两次 `get_collections()` 失败
- **THEN** 系统在第三次重试成功，返回可用客户端

#### Scenario: 全部重试失败
- **WHEN** 5 次重试全部失败
- **THEN** 系统抛出异常，`_client` 保持 `None`

### Requirement: Collection 初始化不吞异常
`_ensure_collection()` SHALL 只在 `create_collection` 遇到 collection 已存在的并发冲突时忽略异常，其余异常 MUST 透传。

#### Scenario: get_collections 连接失败
- **WHEN** Qdrant 不可达导致 `get_collections()` 抛 `ConnectError`
- **THEN** 异常透传到 `_init_client()` 的重试逻辑

#### Scenario: 并发创建 collection 冲突
- **WHEN** `create_collection` 因 collection 已存在而抛 `UnexpectedResponse`
- **THEN** 系统静默忽略该异常

### Requirement: 操作级自动重连
对 `upsert`、`delete`、`query_points`、`count`、`set_payload` 操作，SHALL 在遇到 `ConnectionError` / `TimeoutError` / 5xx `UnexpectedResponse` 时自动重置客户端并重试，最多 3 次，间隔 3s。

#### Scenario: Qdrant 运行中重启后的 upsert
- **WHEN** 一次 `upsert` 因 Qdrant 重启而失败
- **THEN** 系统自动重建连接并重试，最终写入成功

#### Scenario: 重试全部失败
- **WHEN** 3 次操作重试全部失败
- **THEN** 系统抛出最后一次异常

### Requirement: 双锁分工
同步代码（`__new__` 中的单例 dict 操作）MUST 使用 `threading.Lock`，异步 I/O（`_init_client` 中的网络连接）MUST 使用 `asyncio.Lock`。

#### Scenario: 并发初始化时只创建一个连接
- **WHEN** 10 个协程同时首次调用 `get_qdrant_client()`
- **THEN** 只创建一个 `AsyncQdrantClient` 实例，其余协程等待后复用
