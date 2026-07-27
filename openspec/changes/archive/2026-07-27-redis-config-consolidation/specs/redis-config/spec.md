## ADDED Requirements

### Requirement: Redis 配置通过 REDIS_HOST/PORT/PASSWORD 三件套注入

系统 SHALL 通过 `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD` 三个环境变量注入 Redis 连接信息，且 SHALL 仅此三个。支持任意 DB 编号的 `REDIS_DB` / `REDIS_URL` 等环境变量 MUST NOT 作为连接配置来源（`extra="ignore"` 静默忽略）。

#### Scenario: 三件套正常工作

- **WHEN** 进程启动且 `REDIS_HOST=10.0.0.1`、`REDIS_PORT=6379`、`REDIS_PASSWORD=secret`
- **THEN** 缓存连接使用它们连接 `10.0.0.1:6379`（默认 `db=0`），队列连接则以此为基础拼接 `redis://:secret@10.0.0.1:6379/1` 供 FastStream 使用

#### Scenario: REDIS_PASSWORD 为空

- **WHEN** `REDIS_PASSWORD` 未设置或为空字符串
- **THEN** 拼接的 URL 格式为 `redis://host:port/{db}`（不含 `:@`），同时 `RedisClient(host=, port=, db=, password="")` 以无密码模式连接

### Requirement: 业务缓存与队列通过 db 编号隔离

系统 SHALL 在代码层面固化 Redis db 分库：业务缓存（会话/序列号）使用 `db=0`，FastStream 异步任务队列使用 `db=1`。此分库 SHALL 为代码常量，MUST NOT 通过环境变量可配，以确保不同环境的运行时行为一致。

#### Scenario: 业务缓存使用 db=0

- **WHEN** 调用 `get_redis_client()` 或 `get_redis()` 且未显式传 `db`
- **THEN** 连接 `redis://:pwd@host:port/0`，即默认 `db=0`

#### Scenario: 队列使用 db=1

- **WHEN** FastStream `RedisBroker` 建立连接
- **THEN** 连接 URL 固定包含 `/1`（由 `config.py` 的 `_FASTSTREAM_REDIS_DB = 1` 常量控制），与业务缓存 `db=0` 隔离

### Requirement: FASTSTREAM_REDIS_URL 为计算属性

系统 SHALL 通过 `settings.FASTSTREAM_REDIS_URL` 提供 FastStream 队列连接 URL。此属性 SHALL 由 `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD` + 代码常量 `_FASTSTREAM_REDIS_DB=1` 用 f-string 拼接而成，MUST NOT 接受同名环境变量的覆盖。

#### Scenario: 计算 URL 格式正确

- **WHEN** `REDIS_HOST=myhost.example.com`、`REDIS_PORT=6380`、`REDIS_PASSWORD=p@ss`
- **THEN** `settings.FASTSTREAM_REDIS_URL` 为 `redis://:p@ss@myhost.example.com:6380/1`

#### Scenario: 同名环境变量被忽略

- **WHEN** 进程环境中存在 `FASTSTREAM_REDIS_URL=redis://:fake@evil:9999/9` 变量
- **THEN** `settings.FASTSTREAM_REDIS_URL` 仍然从三件套计算得出，不读取该环境变量
