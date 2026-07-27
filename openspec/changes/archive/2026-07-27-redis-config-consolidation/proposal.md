## Why

后端 Redis 配置存在三个问题需要一并解决：(1) `REDIS_DB` 字段虽被定义但没有任何业务代码读取，属死配置；(2) 后端实际只认 `REDIS_URL`，但 k8s 环境注入的是 `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD` 分拆式变量，两者脱节导致部署时 Redis 连接 fallback 到代码默认值；(3) FastStream 异步队列的配置注入方式在 5 个文件中三套不一（`settings`、`os.getenv`、`DEFAULT_REDIS_URL` 常量），形成技术债。

## What Changes

- **删除** `Settings.REDIS_URL`、`Settings.REDIS_DB`、`Settings.FASTSTREAM_REDIS_URL`（BREAKING）：不再使用 URL 格式注入 Redis 配置
- **新增** `Settings.REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD`：环境变量收敛为三件套，host/port 进 ConfigMap，password 进 Secret
- **db 分库下沉为代码常量**：业务缓存 `db=0` 保持调用点硬编码；FastStream 队列 `db=1` 固化在 `config.py` 的模块级常量 `_FASTSTREAM_REDIS_DB` 中
- **`Settings.FASTSTREAM_REDIS_URL` 改为 `@property`**：由 host/port/password + `_FASTSTREAM_REDIS_DB` 用 f-string 拼接 URL，对外接口名不变，调用方零改动
- **删除 `utils/constants.DEFAULT_REDIS_URL` 常量**：所有 `os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)` 统一走 `settings.FASTSTREAM_REDIS_URL`
- **清理 producer/scheduler/knowledge_service 的三处 `os.getenv` 技术债**：改为统一从 settings 获取
- **删除 `app/core/redis.py` 的 `_parse_redis_url` 函数**：`_REDIS_HOST` / `_REDIS_PORT` / `_REDIS_PASSWORD` 直接从 `settings.REDIS_HOST/PORT/PASSWORD` 读取
- **同步 `.env.*` 和 `k8s/configmap.yaml`**：反映新的三件套字段

## Capabilities

### New Capabilities
- `redis-config`: Defines the Redis connection configuration pattern — inject via REDIS_HOST/PORT/PASSWORD triples only, enforce db partitioning (0=cache, 1=queue) as code-level constants, and supply a computed FASTSTREAM_REDIS_URL property to FastStream without exposing db in environment variables.

### Modified Capabilities
- *(None — backend-config spec covers the loading framework, not individual field names)*

## Impact

- **app/core/config.py**: Delete 3 fields, add 3 fields + 1 property + 1 module-level constant
- **app/core/redis.py**: Delete `_parse_redis_url`, replace with direct settings access
- **utils/constants.py**: Delete `DEFAULT_REDIS_URL` (and its exports from other modules)
- **utils/producer.py / scheduler/scheduler.py / app/services/knowledge_service.py**: Replace `os.getenv("FASTSTREAM_REDIS_URL")` with `settings.FASTSTREAM_REDIS_URL`
- **consumer/redis_streams_adapter.py**: Change default parameter from `DEFAULT_REDIS_URL` to lazily read from settings
- **tests/unit/test_async_core.py**: Remove `DEFAULT_REDIS_URL` assertion
- **tests/unit/test_scheduler.py**: Rewrite 3 store-url tests (source semantics changed from env to settings)
- **backend/.env / .env.development / .env.production / .env.example**: Split `REDIS_URL` into `REDIS_HOST`/`PORT`/`PASSWORD`, remove `FASTSTREAM_REDIS_URL`
- **k8s/configmap.yaml**: Remove `REDIS_DB`; `REDIS_HOST`/`REDIS_PORT` remain (now wired to actual code)
- No API surface changes, no database schema changes, no new dependencies
