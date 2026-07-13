## Why

后端目前只有一个 FastAPI 启动模板（单文件 `backend/main.py`），没有分层、没有配置体系、没有数据库和迁移。要把它演进成一个承载 AI 客服业务（FastAPI + LangGraph）的企业级后端，需要先搭好一个**可扩展、可测试、多环境隔离**的工程骨架。现在搭骨架是为了避免业务代码开始膨胀后才补结构导致的重构成本。

## What Changes

- 建立 `backend/app/` 分层包结构：`core / api / agents / models / schemas / services / repositories / utils`，明确单向依赖（api → services → repositories → models）。
- 引入基于 `pydantic-settings` 的多环境配置：`.env.development / .env.staging / .env.production`，由真实环境变量 `APP_ENV` 决定加载哪个文件；`.env.example` 作为模板进 git，其余环境文件不进 git。
- 接入 SQLAlchemy 2.0 async 作为 ORM，提供全局 async engine 与请求级 session 依赖注入。
- **新增 Alembic** 做数据库迁移（`alembic/` + 改造为 async 的 `env.py`），`models/__init__.py` 导出全部模型以支持 autogenerate。
- 引入统一 HTTP 异常处理与统一响应体约定。
- 提供 `/health` 健康检查端点。
- 预留 LangGraph Agent 编排目录 `agents/`（一个 agent 一个子包），本期只建目录骨架与 LLM 客户端封装，不实现具体 agent 业务。
- 调整 `backend/main.py` 为真正的应用入口（创建 app、挂中间件、聚合路由、注册异常处理、lifespan 管理）。

> 注：用户认证/权限、Redis、消息队列、后台任务等企业级能力在本期**仅预留目录或单例位置**，不实现具体逻辑，留给后续 change。

## Capabilities

### New Capabilities

- `backend-config`: 多环境配置加载能力——通过 `APP_ENV` 选择 `.env` 文件，pydantic-settings 优先级（真实环境变量 > .env > 默认值），必填项校验。
- `app-bootstrap`: FastAPI 应用启动能力——app 创建、lifespan 资源管理、CORS/中间件挂载、路由聚合（`/api/v1`）、健康检查端点。
- `db-access`: 数据库访问能力——async engine/session 单例与请求级依赖注入、Alembic 迁移工作流（init + autogenerate + upgrade）。
- `http-error-handling`: 统一 HTTP 错误处理能力——自定义业务异常 → 统一响应体映射、未捕获异常兜底。

### Modified Capabilities

<!-- 无现有 spec，全部为新增。openspec/specs/ 当前为空。 -->

## Impact

- **代码**：重写 `backend/main.py`；新增 `backend/app/` 整个包；新增 `backend/alembic/`、`backend/alembic.ini`、`backend/.env.example`、`backend/.gitignore`、`backend/tests/`。
- **依赖**：`backend/pyproject.toml` 新增 `pydantic-settings`、`sqlalchemy[asyncio]`、`asyncpg`、`alembic`、`redis`（可选预留）等。
- **API**：新增 `/health`、`/api/v1/...` 路由前缀约定；原 `/` 与 `/items/{id}` 模板路由移除。
- **配置**：开发需复制 `.env.example` 为 `.env.development` 并填值；启动需带 `APP_ENV` 环境变量。
- **部署**：生产/预发部署需以环境变量形式提供 `APP_ENV` 及敏感配置（SECRET_KEY、DATABASE_URL、LLM_API_KEY 等）。
