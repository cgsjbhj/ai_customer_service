# app-bootstrap Specification

## Purpose
TBD - created by archiving change init-backend. Update Purpose after archive.
## Requirements
### Requirement: FastAPI 应用创建

`app.main:app` SHALL 是一个 FastAPI 应用实例，其 `title` 与 `version` 取自配置（`settings.APP_NAME` / 包版本）。应用 MUST 在导入时即可被 ASGI 服务器（uvicorn）加载。

#### Scenario: 应用可被 uvicorn 加载

- **WHEN** 执行 `APP_ENV=development uvicorn app.main:app`
- **THEN** 应用成功启动并监听指定端口，无导入错误

### Requirement: 生命周期资源管理

应用 SHALL 通过 lifespan 上下文管理共享资源的初始化与释放：启动时创建数据库 engine 等昂贵资源，关闭时正确释放（dispose engine、关闭连接池）。

#### Scenario: 应用关闭释放连接池

- **WHEN** 应用收到关闭信号（SIGTERM）
- **THEN** 数据库 engine 被正确 dispose，连接池关闭，无连接泄漏

### Requirement: CORS 中间件

应用 SHALL 挂载 CORS 中间件，允许的来源列表来自配置 `settings.CORS_ORIGINS`。

#### Scenario: 跨域请求被允许来源放行

- **WHEN** 来自 `settings.CORS_ORIGINS` 内来源的浏览器发起预检 `OPTIONS` 请求
- **THEN** 响应包含正确的 CORS 头并放行

#### Scenario: 非允许来源不放行

- **WHEN** 来自 `settings.CORS_ORIGINS` 之外来源的请求
- **THEN** 响应不带该来源的 `Access-Control-Allow-Origin` 头

### Requirement: 业务路由无前缀挂载

应用 SHALL 在根路径下（无 `/api/v1` 前缀）挂载业务路由聚合（`app.api.router`）。业务端点与健康检查端点 MUST 共享根路径命名空间；新增端点需避开 FastAPI 占用路径（`/docs`、`/openapi.json`、`/redoc`）与健康检查 `/health`。配置中 MUST NOT 存在 API 前缀相关字段（如 `API_V1_PREFIX`）。

#### Scenario: 业务端点挂载在根路径

- **WHEN** 客户端请求 `/<endpoint>`（无前缀）
- **THEN** 请求被路由到对应的业务 endpoint 处理器

### Requirement: 健康检查端点

应用 SHALL 暴露 `GET /health` 端点，无需认证，返回应用存活状态。响应 MUST 包含状态标识（如 `status: ok`），可包含版本/环境等非敏感信息。

#### Scenario: 健康检查成功

- **WHEN** 客户端发起 `GET /health`
- **THEN** 返回 HTTP 200 且响应体包含表示健康的状态字段

### Requirement: 旧模板路由移除

`backend/main.py` 中的演示路由 `GET /` 与 `GET /items/{item_id}` MUST 被移除，不再保留模板代码。

#### Scenario: 根路径不再返回 Hello World

- **WHEN** 客户端发起 `GET /`
- **THEN** 不再返回 `{"Hello": "World"}`（应为 404 或由应用定义的其他行为）

