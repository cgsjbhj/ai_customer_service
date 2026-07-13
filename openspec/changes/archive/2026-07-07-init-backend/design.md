## Context

`GMCustomerService` 是一个 AI 客服系统，后端定位为「完整企业级」服务，技术栈为 **FastAPI 0.139 + LangGraph 1.2 + Python 3.12.7**，依赖用 **uv** 管理（`backend/pyproject.toml` + `uv.lock`）。当前 `backend/` 仅有一个 FastAPI 启动模板 `main.py`（含 `/` 和 `/items/{id}` 演示路由），无分层、无配置体系、无数据库与迁移。

本 change 的任务是搭建工程骨架，使后续 AI 客服业务（会话、消息、知识库、Agent 编排）能在清晰、可测、多环境隔离的结构上展开。项目已采用 openspec 做 spec 驱动开发，并已通过 brainstorming 阶段确认了关键决策。

## Goals / Non-Goals

**Goals:**

- 建立分层、单向依赖的 `backend/app/` 包结构（api → services → repositories → models；agents 为独立编排层）。
- 提供基于 `pydantic-settings` 的多环境配置体系（`APP_ENV` 选择 `.env.{env}` 文件）。
- 接入 SQLAlchemy 2.0 async ORM（全局 engine + 请求级 session 依赖注入）。
- 接入 Alembic 异步迁移工作流。
- 提供统一 HTTP 异常处理与统一响应体。
- 提供 `/health` 健康检查与 `/api/v1` 路由前缀约定。
- 预留 LangGraph `agents/` 目录骨架与 LLM 客户端封装。
- 把 `main.py` 改造为真正的应用入口。

**Non-Goals:**

- 不实现任何具体业务功能（用户认证逻辑、会话业务、知识库、真实 Agent 行为）。
- 不实现 Redis/消息队列/后台任务的具体用法，仅预留单例位置或目录。
- 不包含前端代码。
- 不包含 Docker/CI/部署清单（留待后续 change）。
- 不写 `repositories/`、`services/` 的具体业务实现，仅建骨架与基类。

## Decisions

### D1. 分层架构 + 保留 repositories 层

**选择**：`api/endpoints → services → repositories → models`，四层，单向依赖。

**理由**：企业级需要把「HTTP 接入」「业务规则」「数据访问」「数据形状」分开。repository 层封装所有 SQL，使 service 可在 mock repository 下做单元测试（不连库），SQL 优化/换库不波及业务。

**备选**：把 repository 合并进 service（小项目常用）。**否决理由**：本项目预期业务复杂（会话、消息、知识库多实体关系），SQL 与业务混在一起后期难维护、难测。代价（多一层模板代码）用泛型 `BaseRepository` 抵消。

### D2. 配置：`.env.{env}` + pydantic-settings，`APP_ENV` 为真实环境变量

**选择**：`APP_ENV` 必须是系统/容器注入的真实环境变量（不写进任何 `.env`），`config.py` 先读 `APP_ENV` 决定加载 `.env.development|staging|production`。优先级：真实环境变量 > `.env.{env}` 文件 > 代码默认值。敏感必填项（`SECRET_KEY`、`LLM_API_KEY`）用 `Field(...)`，缺失即启动失败。

**理由**：符合 12-factor app；生产可用 K8s Secret/Docker secret 以环境变量覆盖 `.env.production`，使 `.env` 文件即使泄露也不含密钥；`APP_ENV` 不进文件避免「先有鸡还是先有蛋」。

**备选**：① 纯 YAML 多文件（`config.dev.yaml` 等）——否决：密钥易误提交，且 FastAPI 生态主流是 pydantic-settings。② 混合 YAML + .env——否决：多一层加载逻辑，本期复杂度不需要。

### D3. SQLAlchemy 2.0 async（无 SQLModel）

**选择**：SQLAlchemy 2.0 async + `asyncpg` 驱动，`models/`（ORM）与 `schemas/`（Pydantic 契约）分离。

**理由**：成熟、生态完善、复杂关系支持好；ORM 模型与 API 契约生命周期不同（DB 字段如 `password_hash` 不应进响应），分离更安全清晰。

**备选**：SQLModel（FastAPI 作者出品，模型与 schema 合一）——否决：复杂关系（多对多、多态）支持弱于纯 SQLAlchemy，企业级不够稳。

### D4. 引入 Alembic（async 改造）

**选择**：包含 Alembic，`env.py` 改造为 async（`asyncio.run` + `AsyncEngine.begin()`），`models/__init__.py` 导出全部模型以支持 `--autogenerate`。

**理由**：用户在 brainstorming 中明确反转了「不要 Alembic」的初判——企业级多环境部署需要可追溯的 schema 迁移，避免手动 `ALTER` 导致结构漂移。

### D5. 全局状态分层归位

**选择**：
- 不可变常量 → `core/constants.py`
- 单例资源（`settings`/`engine`/`redis`/`llm_client`）→ `core/` 各模块的模块级实例，`settings` 用 `@lru_cache`
- 应用生命周期态 → `main.py` 的 `app.state`

**理由**：禁止把全局状态堆在 `main.py` 或散落各处；多 worker 部署下内存变量不跨进程共享，需共享的状态走 Redis/DB 而非内存全局变量。

### D6. LangGraph agents 独立成层，一个 agent 一个子包

**选择**：`agents/<agent-name>/{graph,state,nodes,tools}.py`，本期仅建目录与 LLM 客户端封装。

**理由**：StateGraph 是有状态编排，与无状态 REST API 是两种编程模型，混在 `api/` 里会混乱；按 agent 分子包便于未来并行扩展多 agent。

## Risks / Trade-offs

- **[分层模板代码增加]** 简单 CRUD 要写 endpoint/service/repository/model/schema 五处 → **缓解**：泛型 `BaseRepository` 提供默认 CRUD；简单实体 service 可做薄转发。
- **[.env 文件误提交 git]** 密钥泄露风险 → **缓解**：`.gitignore` 忽略 `.env.*`（放行 `.env.example`）；`Field(...)` 必填校验使空配置启动失败；后续可加 pre-commit 钩子扫描。
- **[`APP_ENV` 静默错配]** 拼错或未设导致加载默认 development → **缓解**：`config.py` 校验 `APP_ENV` 必须在 `{development,staging,production}` 内，非法值立即抛错。
- **[Alembic async env.py 非标准]** 官方默认生成同步 env.py → **缓解**：严格按 SQLAlchemy 官方 async migration recipe 改造，不自行发明。
- **[agents 目录空骨架可能误导]** 让人以为 agent 已实现 → **缓解**：在 `agents/README.md` 与各子包 docstring 标注「骨架，业务见后续 change」。

## Migration Plan

本项目为全新后端，无存量数据迁移：

1. 在 `backend/` 下建 `app/`、`alembic/`、`tests/`、`.env.example`、`.gitignore`。
2. 复制 `.env.example` 为 `.env.development` 并填本地值（不进 git）。
3. `uv add` 安装新依赖。
4. `APP_ENV=development alembic revision --autogenerate -m init` 生成首个空/初始迁移。
5. `APP_ENV=development alembic upgrade head` 建表。
6. `APP_ENV=development uvicorn app.main:app --reload` 启动，访问 `/health` 验证。

**回滚**：因是骨架初始化，回滚即删除 `backend/app/`、`backend/alembic/` 并恢复 `main.py` 到模板状态；无数据影响。

## Open Questions

- **LLM provider 选型**：本期 `agents/llm.py` 默认按 OpenAI 兼容接口（`LLM_BASE_URL` + `LLM_API_KEY`）封装，具体 provider（OpenAI / 国内厂商 / 自托管）留待业务 change 决定。
- **Docker 化**：是否本期一并产出 `Dockerfile` + `docker-compose.yml`（含 DB/Redis）？当前 Non-Goal，可后续 change。
- **日志方案**：`core/logging.py` 本期先用标准库 `logging` 结构化配置，是否引入 `loguru`/`structlog` 留待后续。
