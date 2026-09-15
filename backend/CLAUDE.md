# CLAUDE.md

> 全局交互规范见 `~/.claude/CLAUDE.md`；本文件仅述 backend 本身。

## 项目定位

FastAPI + LangGraph 驱动的 AI 客服后端，当前为骨架阶段。

**技术栈**：Python ≥3.12.7 · FastAPI · SQLAlchemy 2.0 async (asyncpg) · Alembic (async) · pydantic-settings · LangGraph · loguru · uv · ruff · pytest · FastStream

## 目录结构

非必要不新增目录，新加代码必须按照放置归拢在下面指定位置

| 目录 / 文件 | 定位 | 说明 |
|-------------|------|------|
| `utils/` | 公用工具包 | 无 app 依赖，消费者/定时任务可直接引入（如 `logger_setup.py`） |
| `app/urls.py` | 路由注册聚合 | `register_urls(app)` 统一注册所有路由，`main.py` 只调用此函数 |
| `app/middlewares/` | 中间件包 | 每个中间件一个模块，`registry.py` 聚合注册，新增中间件不需要改 `main.py` |
| `app/agents/` | LangGraph Agent | 一 agent 一子包，LLM 统一经 `llm.py:get_llm()` 获取 |
| `app/models/` | 数据模型 | SQLAlchemy ORM 模型，**新模型必须在 `__init__.py` 导入，否则 autogenerate 漏表** |
| `app/schemas/` | Pydantic 契约 | 请求/响应数据结构，与 ORM 解耦 |
| `app/repositories/` | 数据访问层 | 纯 CRUD，通过 `ActiveQuery` 自动过滤逻辑删除，禁止拼 SQL |
| `app/services/` | 业务层 | 业务规则编排，调用 repositories 和 agents |
| `app/api/endpoints/` | 路由处理函数 | 只做参数解析 + 调 service，不写业务逻辑；每个模块定义 `router = APIRouter()` |
| `app/api/deps.py` | 依赖注入 | `get_db` / `get_current_user` / `require_admin` 等 FastAPI 依赖 |
| `app/utils/` | app 内工具 | 有 app 依赖的纯函数（如 JWT 编解码 `security.py`） |
| `app/core/config.py` | 全局配置单例 | `settings = get_settings()`，pydantic-settings 加载 `.env.{APP_ENV}` |
| `app/core/database.py` | 全局 DB engine | 进程级唯一 async engine，**禁止每请求新建** |
| `app/core/redis.py` | 全局 Redis 客户端 | 模块级单例，懒加载 + 连接池复用 |
| `app/core/exceptions.py` | 异常体系 | `AppException` 基类 + 4 个全局异常处理器，业务层**禁止直接抛 `HTTPException`** |
| `app/core/constants.py` | 常量定义 | `ErrorCode` 业务错误码枚举、分页默认值等 |

## 架构红线

### 请求方法

必须使用POST方法创建接口，禁止使用除POST以外其它请求方法

### 禁止自己造轮子
优先使用框架/库原生能力（FastAPI DI、SQLAlchemy ORM、LangGraph），禁止手写 SQL、手动解析请求体、手动管理数据库连接。除非用户明确要求或原生方法无法满足。

### 路由
业务端点与健康检查均挂根路径，无前缀。所有路由在 `app/urls.py` 的 `register_urls(app)` 中统一注册。新增路由步骤：
1. 在 `app/api/endpoints/` 下新建模块，定义 `router = APIRouter()`
2. 在 `app/api/router.py` 中 `router.include_router(...)`（auth 除外——auth 由 `urls.py` 直接挂载）
3. 在 `urls.py` 中无需额外修改（`api_router` 自动聚合）

**认证规则**（`app/urls.py` 第38行）：
- `api_router` 整体加 `dependencies=[Depends(get_current_user)]` → 除 login/register 外全部必须先登录
- `health.router`、`auth.router` 单独挂载，不继承全局认证
- `auth.router` 中 `/me`、`/change-password` 在各自 handler 内用 `Depends(get_current_user)` 局部保护

### DB session
进程级唯一 async engine，**禁每请求新建**；session 经 `get_db` 注入。

### 异步上下文禁止同步阻塞调用

异步上下文（`async def` 函数、消费者 `process_message`、FastAPI 异步端点、`asyncio.run` 入口）内，**禁止直接调用同步阻塞 IO**：

- **禁止**：同步 SDK / HTTP 客户端（`openai.OpenAI`、`requests`、同步 `qdrant_client.QdrantClient` 等）、同步数据库驱动、`time.sleep`、大文件同步 IO。
- **必须**使用 async 等价物：`AsyncOpenAI`、`AsyncQdrantClient`、`asyncpg`、`asyncio.sleep`、`aiofiles` 等。

> 原因：后端是 FastAPI + 消费者全异步架构，多个消费者/请求共享同一事件循环。同步阻塞调用会独占事件循环、冻结全部并发协程（实例：同步 `embed_texts` 678 条阻塞 28.5s，冻结全部客服对话处理）。

**例外（三项全部满足、PR 标注评审通过后方可）**：
1. 库确无 async 版本（评审确认，非「图省事」）；
2. 用 `asyncio.to_thread(...)` 包裹，不在事件循环线程执行；
3. 单次调用耗时短或有明确上限。

违反此规则的代码不得合并。

### Redis 多命令操作必须用 Lua 脚本保证原子性

涉及多个 Redis 命令的读写（「读后条件写」「读-改-写」等），**必须**封装为 Lua 脚本经 `RedisClient.execute_lua_script` 原子执行，**禁止** GET+SET 两步走。

- 脚本文件放 `app/core/lua_scripts/*.lua`，按文件名懒加载（无需启动接线；`evalsha` 遇 NoScriptError 自动重载）
- 单命令操作（如 `EXPIRE`、`SETNX`）原生原子，不必包 Lua
- Lua 执行失败（`execute_lua_script` 返回 `False`）按 fail-loud 上抛处理，**禁止**降级为非原子路径

> 原因：多命令往返间存在竞态窗口——GET 与 SET 之间 key 过期会复活旧值、并发写互相覆盖（实例：`resolve_session` 旧 GET→SET 实现的并发首条消息双 uuid 裂会话、过期复活旧 session_id）；Redis 单线程执行 Lua 天然串行。

### 已知异常禁止 try-catch 控制流

已知可预期的错误状态（如错误码、资源不存在），禁止 `raise` + `try-catch` 做控制流。函数返回 `Optional` 或 `bool`，调用方判空/判返回值分流。异常仅用于意外错误。

### 统一响应
成功/错误均为 `{code, msg, data}`。业务层**禁止直接抛 `HTTPException`**，必须抛 `AppException` 子类，错误码取 `core/constants.py:ErrorCode`。

### 逻辑删除
**所有模型必须逻辑删除**（`is_deleted: int`，0=未删，1=已删）。CURD 经 `ActiveQuery` 自动过滤，不走 `db.delete()`。`User.is_active`（启用/禁用）与 `is_deleted` 独立。

### 中间件
所有中间件代码放在 `app/middlewares/` 包下。新增中间件步骤：
1. 在 `app/middlewares/` 下新建模块，实现 `setup_<name>_middleware(app)` 函数
2. 在 `registry.py` 顶部 import 该函数并加入 `_SETUP_ORDER` 列表
3. `main.py` 只需调用 `register_middlewares(app)`，不写具体中间件逻辑

**注意**：FastAPI 内部逆序处理中间件栈，**越需要优先执行的中间件越要放在 `_SETUP_ORDER` 后面**。例如 `request_id` 需优先于 `request_log` 设置上下文，所以 `request_id` 排在 `request_log` 之后。

### 日志规范

日志基于 **loguru**，位于 `utils/logger_setup.py`（公用工具包，无 app 依赖，消费者/定时任务直接引入）。

```python
from utils.logger_setup import logger

logger.info("消息")  # 自动 JSON 输出（含 level/timestamp/file_path/local_ip/request-id）
```

## Ruff 规则

- `line-length = 120`；`known-first-party = ["app", "utils"]`；`alembic/versions/` 排除
- **不开 UP**：保留 `typing.Optional/List/Dict`，勿用 `X | None` / `list[T]`
- `ignore B008`：FastAPI `Depends()` 在默认参数里是官方惯用法

## 测试规范（AI 强制执行）

### 测试基础设施

测试基于 **pytest + pytest-asyncio + pytest-cov**，配置在 `pyproject.toml`：

- 异步测试自动识别（`asyncio_mode = auto`）
- fixture 循环作用域 = function（避免 asyncpg 事件循环冲突）
- **覆盖率阈值：70%**（`--cov-fail-under=70`），低于此值测试套件失败

### 关键 Fixture（`tests/conftest.py`）

| Fixture | 说明 |
|---------|------|
| `client` | 同步 `TestClient`，无 DB 覆盖 |
| `db_session` | 异步，事务级回滚，自动 `create_all` 建表 |
| `db_client` | 异步 httpx `AsyncClient`，覆盖 `get_db` 依赖 |
| `auth_client` | 已登录普通用户（含 Bearer token） |
| `admin_auth_client` | 已登录管理员（含管理员角色 + Bearer token） |

### 跑测试

```bash
# 全量（推荐）
.venv/bin/python3 -m pytest

# 全量 + 覆盖率
.venv/bin/python3 -m pytest --cov=app --cov-report=term-missing

# 仅集成测试
.venv/bin/python3 -m pytest tests/integration/ -v

# 仅单元测试
.venv/bin/python3 -m pytest tests/unit/ -v

# 指定文件
.venv/bin/python3 -m pytest tests/integration/test_auth.py -v

# 指定测试类/方法
.venv/bin/python3 -m pytest tests/integration/test_auth.py::TestLogin -v
```

### 新增测试的规则

1. **新增端点**：必须在 `tests/integration/` 中补充对应集成测试（正向 + 异常路径）
2. **新增 service/repository**：必须在 `tests/unit/` 中补充单元测试
3. **修改 fixture**：必须运行 `tests/integration/` 全量确认不破坏已有 fixture
4. **测试数据隔离**：使用 `db_session` fixture 自动回滚，禁止手动清理

### AI 修改代码后的强制流程

```bash
# Step 1: 运行全量测试
.venv/bin/python3 -m pytest --cov=app --cov-fail-under=70

# Step 2: 如果失败，分析 pytest 输出中的 FAILED/ERROR
# Step 3: 修复失败测试或代码
# Step 4: 重复 Step 1-3 直到全部通过 + 覆盖率达标
# Step 5: 确认无警告以外的异常输出
```

## 新文件 / 新函数必守约定

- 新 `.py` 文件必须带项目注释头：包含 `# @Project: GMCustomerService`、`# @File: <文件名>`、`# @Author: 作者名`、`# @Date: <日期>`、`# @Desc: <说明>`
- 所有函数必须写 Sphinx 风格文档字符串：包含 `:param`、`:type`、`:return`、`:rtype` 标签，参见现有代码
- 所有函数必须写名类型注解，且必须使用typing包中的类型注解，禁止list、dict、tuple类型注解
- 字符串格式化只能选择f-format或者join拼接的方式
