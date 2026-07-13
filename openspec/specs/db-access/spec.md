# db-access Specification

## Purpose
TBD - created by archiving change init-backend. Update Purpose after archive.
## Requirements
### Requirement: Async Engine 单例

系统 SHALL 在 `app.core.database` 提供全局唯一的 SQLAlchemy async engine（基于 `create_async_engine`，连接串取自 `settings.DATABASE_URL`）。同一进程内 MUST 复用同一 engine 实例，禁止每个请求新建 engine。

#### Scenario: 多处复用同一 engine

- **WHEN** 多个模块从 `app.core.database` 导入 engine
- **THEN** 它们引用的是同一个 `AsyncEngine` 实例

### Requirement: 请求级数据库 Session 依赖注入

系统 SHALL 提供依赖 `get_db`（FastAPI `Depends`），为每个请求提供独立的 `AsyncSession`，并在请求结束时关闭该 session。

#### Scenario: 请求结束自动关闭 session

- **WHEN** 一个请求使用 `Depends(get_db)` 获取 session 并完成处理
- **THEN** 该 session 被关闭，不留悬挂连接

#### Scenario: 不同请求获得独立 session

- **WHEN** 两个并发请求各自通过 `Depends(get_db)` 获取 session
- **THEN** 它们拿到的是不同的 `AsyncSession` 实例

### Requirement: Alembic 迁移工作流可用

系统 SHALL 提供配置为 async 的 Alembic 迁移环境（`alembic.ini` + `alembic/env.py`），`env.py` MUST 从应用配置读取数据库 URL。以下命令 MUST 可用：`alembic revision --autogenerate`、`alembic upgrade head`、`alembic downgrade`。

#### Scenario: 生成迁移脚本

- **WHEN** 执行 `APP_ENV=development alembic revision --autogenerate -m "init"`
- **THEN** 在 `alembic/versions/` 下生成迁移脚本，内容反映 `models/` 当前定义

#### Scenario: 应用迁移到最新版本

- **WHEN** 执行 `APP_ENV=development alembic upgrade head`
- **THEN** 数据库 schema 更新到最新迁移版本

### Requirement: 模型导出以支持自动生成

`app.models.__init__` SHALL 导入并导出所有 ORM 模型，使 Alembic `--autogenerate` 能发现全部表。新增模型时 MUST 在该 `__init__.py` 注册，否则视为遗漏。

#### Scenario: 新增模型未注册导致 autogenerate 漏表

- **WHEN** 新增 `models/foo.py` 定义 `Foo` 但未在 `models/__init__.py` 导入，执行 `alembic revision --autogenerate`
- **THEN** 生成的迁移不包含 `Foo` 表（提示开发者模型未注册）

### Requirement: 声明式基类与公共混入

系统 SHALL 在 `app.models.base` 提供统一的 `DeclarativeBase` 及公共混入（如主键、创建/更新时间戳），所有模型 MUST 继承自该基类以保证命名约定一致。

#### Scenario: 模型继承统一基类

- **WHEN** 定义新模型 `User`
- **THEN** `User` 继承自 `app.models.base` 的 `Base`，并自动获得公共字段（如 `id`、`created_at`）

