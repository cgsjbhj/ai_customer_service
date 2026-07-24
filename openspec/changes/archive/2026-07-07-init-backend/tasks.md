# Implementation Tasks

> 实现顺序遵循依赖方向：基础设施 → 数据层 → 业务骨架 → 接入层 → 入口 → 迁移 → 测试 → 质量检查。
> 每个任务完成后用 `ruff format` + `ruff check` 校验对应文件。

## 1. 项目配置与依赖

- [x] 1.1 在 `backend/pyproject.toml` 添加依赖：`pydantic-settings`、`sqlalchemy[asyncio]`、`asyncpg`、`alembic`，并在 `[tool.ruff]` 配置行长度与 target-version（py312）
- [x] 1.2 执行 `uv lock` 与 `uv sync` 确认依赖可解析安装
- [x] 1.3 在 `backend/` 创建 `.gitignore`：忽略 `.env`、`.env.*` 但放行 `.env.example`，并忽略 `__pycache__/`、`.venv/` 等
- [x] 1.4 在 `backend/` 创建 `.env.example`（按 design 中的模板，含全部配置项与中文注释）
- [x] 1.5 在 `backend/` 创建 `.env.development`（本地真实值，不进 git）

## 2. core 基础设施层

- [x] 2.1 创建 `backend/app/__init__.py`
- [x] 2.2 实现 `app/core/config.py`：`APP_ENV` 校验、`Settings(BaseSettings)`、`get_settings`（lru_cache）、`settings` 单例；必填项 `SECRET_KEY`/`LLM_API_KEY` 用 `Field(...)`
- [x] 2.3 实现 `app/core/constants.py`：错误码枚举与通用常量（分页大小等）
- [x] 2.4 实现 `app/core/database.py`：`create_async_engine` 单例 `engine`、`async_sessionmaker`、`get_db` 异步依赖
- [x] 2.5 实现 `app/core/logging.py`：基于标准库 `logging` 的结构化配置
- [x] 2.6 实现 `app/core/exceptions.py`：`AppException` 基类、统一响应工具、全局异常处理器（业务异常、`HTTPException`、`RequestValidationError`、未捕获异常兜底）
- [x] 2.7 （预留）实现 `app/core/redis.py`：仅声明连接获取函数骨架，不接入真实 Redis

## 3. models / schemas 层

- [x] 3.1 实现 `app/models/base.py`：`DeclarativeBase` 子类 `Base` + 公共混入（`id`、`created_at`、`updated_at`）
- [x] 3.2 创建占位模型（如 `app/models/__init__.py` 导出 `Base`，暂无业务模型），确保 `models/__init__.py` 存在供 Alembic autogenerate
- [x] 3.3 实现 `app/schemas/common.py`：统一响应体包装（`ApiResponse`、分页结构）

## 4. repositories / services / agents 骨架

- [x] 4.1 实现 `app/repositories/base.py`：泛型 `BaseRepository[ModelType]`（含 `get`/`add`/`update`/`delete` 基础方法骨架）
- [x] 4.2 创建 `app/repositories/__init__.py`（空骨架）
- [x] 4.3 创建 `app/services/__init__.py`（空骨架）
- [x] 4.4 实现 `app/agents/llm.py`：基于 `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL` 的 LLM 客户端封装骨架
- [x] 4.5 创建 `app/agents/customer_service/` 子包骨架（`graph.py`/`state.py`/`nodes.py`/`tools.py` + `__init__.py`），各文件标注「骨架，业务见后续 change」
- [x] 4.6 创建 `app/utils/__init__.py`（空骨架）

## 5. api 接入层

- [x] 5.1 实现 `app/api/deps.py`：导出 `get_db`（从 core.database 重导出）、`get_current_user` 占位依赖
- [x] 5.2 实现 `app/api/v1/endpoints/health.py`：`GET /health` 返回 `{status: ok, env, version}`
- [x] 5.3 实现 `app/api/v1/router.py`：聚合 `health` 等子路由为 `APIRouter`
- [x] 5.4 创建 `app/api/v1/__init__.py`、`app/api/v1/endpoints/__init__.py`、`app/api/__init__.py`

## 6. 应用入口 main.py

- [x] 6.1 重写 `backend/main.py` 为 `app/main.py`（或保留 `backend/main.py` 作为薄转发）：创建 `FastAPI(title=settings.APP_NAME)`、lifespan 管理 engine、挂 CORS 中间件、`include_router(settings.API_V1_PREFIX)`、注册全局异常处理器
- [x] 6.2 移除旧模板路由 `GET /` 与 `GET /items/{item_id}`

## 7. Alembic 迁移环境

- [x] 7.1 在 `backend/` 执行 `alembic init alembic` 生成迁移目录
- [x] 7.2 改造 `alembic/env.py` 为 async：用 `asyncio.run` + `AsyncEngine.begin()` 包裹，从 `app.core.config.settings` 读取 `DATABASE_URL`，导入 `app.models` 元数据
- [x] 7.3 配置 `alembic.ini` 的 `script_location` 指向 `alembic`
- [x] 7.4 执行 `APP_ENV=development alembic revision --autogenerate -m "init"` 验证可生成（预期生成空/初始迁移）
- [x] 7.5 执行 `APP_ENV=development alembic upgrade head` 验证可应用

## 8. tests 骨架

- [x] 8.1 创建 `backend/tests/__init__.py`、`backend/tests/conftest.py`（含测试用 settings/客户端 fixture 骨架）
- [x] 8.2 创建 `backend/tests/unit/` 与 `backend/tests/integration/` 目录骨架
- [x] 8.3 编写 `tests/integration/test_health.py`：验证 `GET /health` 返回 200 与 `status: ok`

## 9. 质量检查与验证

- [x] 9.1 执行 `ruff format .` 格式化全部新增 Python 文件
- [x] 9.2 执行 `ruff check .` 确保零警告
- [x] 9.3 启动 `APP_ENV=development uvicorn app.main:app --reload`，访问 `/health` 与 `/docs` 验证可正常运行
- [x] 9.4 验证 `.env.development` 不在 `git status` 待提交列表中
