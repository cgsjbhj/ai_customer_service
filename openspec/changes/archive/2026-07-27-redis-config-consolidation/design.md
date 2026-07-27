## Context

后端 Redis 连接配置当前处于三岔混乱状态：

1. **`REDIS_DB` 是死配置**：`config.py` 中定义了 `REDIS_DB: int = 0`，但没有任何业务代码读取 `settings.REDIS_DB`。实际的 db 选择由调用点硬编码（`get_redis_client(db=0)`）决定。删除此字段后业务零感知。
2. **k8s 环境变量与代码脱节**：configmap 注入的是 `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` + secret 注入 `REDIS_PASSWORD`，但后端代码只认 `REDIS_URL`。注入的 host/port/password 从未被实际使用（`settings` 没有对应字段，`extra="ignore"` 静默丢弃），导致 k8s 部署时 Redis 连接 fallback 到 `config.py` 默认值，部署断连。
3. **FastStream 队列配置三套不一**：5 个文件以三种方式获取队列 Redis 连接——`settings.FASTSTREAM_REDIS_URL`（consumer/main.py）、`os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)`（producer/scheduler/knowledge_service）、`DEFAULT_REDIS_URL` 常量默认参数（redis_streams_adapter）。不统一增加维护成本。

## Goals / Non-Goals

**Goals:**
- 环境变量收敛为 `REDIS_HOST` / `REDIS_PORT` / `REDIS_PASSWORD` 三件套，host/port 进 ConfigMap，password 进 Secret
- 删除 `REDIS_DB`，db 分库（0=缓存，1=队列）沉淀为代码常量，不走环境变量
- `FASTSTREAM_REDIS_URL` 由三件套 + 代码常量 f-string 拼接，对外名字不变
- 清理 5 处 FastStream 配置获取不统一（统一走 `settings`）
- 删除 `DEFAULT_REDIS_URL` 常量，删除 `_parse_redis_url` 函数

**Non-Goals:**
- 不改变 Redis 客户端架构（仍用 `RedisClient(host, port, db, password)` 分拆传参）
- 不改变 FastStream 的 `RedisBroker` 使用方式（仍吃完整 URL）
- 不改变业务缓存 `db=0` 或队列 `db=1` 的运行时选择
- 不涉及 Qdrant / PostgreSQL 等其他基础设施配置

## Decisions

### 1. 用 `@property` 替代字段提供 `FASTSTREAM_REDIS_URL`

**选项** | **评价** | **选择**
---|---|---
`@property` 计算属性 | 三件套变化时自动重新计算；pydantic 不会从环境变量读取同名字段（环境变量对 `@property` 无效） ✅ | **选**
`@field_validator` 后处理 | 依然需要 `FASTSTREAM_REDIS_URL` 字段定义，环境变量可覆盖，违背"db 不走环境变量" | ❌

**结论**：`@property` 使 `FASTSTREAM_REDIS_URL` 从"字段"变"计算属性"——调用方 `settings.FASTSTREAM_REDIS_URL` 的使用方式不变，但环境变量 `FASTSTREAM_REDIS_URL` 不再生效（`extra="ignore"` 静默丢弃）。这是最干净的做法。

### 2. 用模块常量 `_FASTSTREAM_REDIS_DB` 而非 `Settings` 字段存 db 编号

如果是字段，pydantic 会接受 `FASTSTREAM_REDIS_DB` 环境变量覆盖，违背"db 不走环境变量"的设计意图。前缀 `_` 标记私有，调用方通过拼 URL 间接使用。

### 3. 一律用 f-string 拼 URL（用户明确要求）

```python
auth = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
FASTSTREAM_REDIS_URL = f"redis://{auth}{host}:{port}/{db}"
```

### 4. 同步清 `os.getenv` 技术债而非保留向后兼容

三处 `os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)` 改为统一走 `settings.FASTSTREAM_REDIS_URL`。这消除了配置获取路径的二义性，也修复了一个潜在 bug：`FASTSTREAM_REDIS_URL` 环境变量有值时会绕过 settings 层，与被 property 屏蔽后的环境变量行为不一致。同步改，不留不兼容。

### 5. 三字段同时删除，不分期

`REDIS_URL` / `REDIS_DB` / `FASTSTREAM_REDIS_URL` 同时删除。`config.py` 有 `extra="ignore"`，如果其环境中残留旧变量，会被静默忽略，不会报错。因此无需 deprecation 窗口。

## Risks / Trade-offs

| 风险 | 缓解方案 |
|------|---------|
| **密码含 URL 特殊字符**（`@`/`:`/`/`）时 f-string 直拼破坏 URL 格式 | 当前所有环境密码均为字母数字，无此风险。标为已知边界，如需 URL encode 时开 follow-up。拼接逻辑在 `config.py` 内未来易于加 `urllib.parse.quote()` |
| **`DEFAULT_REDIS_URL` 被外部模块导入引用** | 除已排查的 consumer/producer/scheduler/constants/tests 外，额外 grep 确认无遗漏 |
| **`.env` 文件中 `REDIS_URL` 残留但不再生效** | `extra="ignore"` 保证了即使 `.env` 中有旧变量 pydantic 也不会报错。清理 `.env.*` 文件属例行工作 |
| **consumer `_purge_stale_pending` 函数在连接极慢的环境下可能超时** | 与此 change 无关——`consumer/main.py:66` 的 `aioredis.from_url(settings.FASTSTREAM_REDIS_URL)` 调用方式不变，仅 URL 来源从字段变 property，无行为差异 |
