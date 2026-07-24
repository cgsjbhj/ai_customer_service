# http-error-handling Specification

## Purpose
TBD - created by archiving change init-backend. Update Purpose after archive.
## Requirements
### Requirement: 业务异常基类

系统 SHALL 在 `app.core.exceptions` 提供业务异常基类（如 `AppException`），携带错误码、消息、HTTP 状态码等元数据。业务层 SHALL 抛出该基类的子类而非直接返回 `HTTPException`。

#### Scenario: 业务层抛出业务异常

- **WHEN** service 层遇到业务错误（如资源不存在）并抛出对应业务异常子类
- **THEN** 该异常被全局异常处理器捕获并转为统一响应

### Requirement: 统一响应结构

系统 SHALL 为所有响应（成功与错误）定义统一结构 `{code, msg, data}`：`code` 为整数业务码（成功为 0、错误为非 0 的 1xxx 业务码，定义于 `app.core.constants.ErrorCode`）；`msg` 为人类可读消息；`data` 为业务数据（成功）或错误详情（错误，如字段校验列表），无内容时为 `null`。HTTP 状态码仍由响应行承载标准码（200/400/404/500 等），与业务 `code` 解耦。业务异常与框架异常 MUST 遵循同一结构。

#### Scenario: 成功响应返回统一结构

- **WHEN** 任一业务端点正常处理并返回数据
- **THEN** 响应体为 `{"code": 0, "msg": "ok", "data": {...}}`，HTTP 200

#### Scenario: 业务异常返回统一结构

- **WHEN** 一个业务异常（HTTP 状态码 400，业务码 `1001`）被触发
- **THEN** 响应体为 `{"code": 1001, "msg": "...", "data": null}`，HTTP 状态码为 400

### Requirement: 未捕获异常兜底

系统 SHALL 注册全局异常处理器，捕获所有未被业务异常覆盖的未处理异常，返回 HTTP 500 与统一响应结构，MUST NOT 把内部异常堆栈泄露给客户端（生产环境）。

#### Scenario: 未预期异常返回 500

- **WHEN** 处理请求时抛出非业务异常（如 `KeyError`）
- **THEN** 客户端收到 HTTP 500 与统一响应结构 `{code, msg, data}`，响应体不含完整堆栈信息

### Requirement: HTTPException 兼容

系统 SHALL 兼容 FastAPI 内置 `HTTPException` 与 `RequestValidationError`，将它们也映射为统一响应结构，避免两套错误格式并存。

#### Scenario: 请求参数校验失败

- **WHEN** 客户端发送的请求体不满足 Pydantic schema
- **THEN** 返回 HTTP 422 与统一响应结构，`data` 携带字段校验错误详情

