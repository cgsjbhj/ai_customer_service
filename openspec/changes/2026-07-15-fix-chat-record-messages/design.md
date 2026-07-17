## Context

`GMCustomerService` 是一个 AI 客服系统，后端为 FastAPI + SQLAlchemy async + LangGraph，前端为 Vue 3 + Naive UI。

群聊记录模块在 change `2026-07-13-chat-record-sync` 中开发，已完成以下部分：
- **数据层**（已完成）：`ChatRecordDay` 模型、`chat_record_days` 表、schemas、repository
- **后端端点**（需修复）：3 个 GET 端点（应改为 POST）
- **前端页面**（需修复）：API 调用使用 `request.get()`（应改为 `request.post()`）
- **数据采集**（scheduler）：依赖企微 C-SDK，开发环境无法运行，需 mock 测试

当前问题：
1. 端点使用 GET 而非设计约定的 POST
2. 聊天记录消息数组未正确展示在页面上

## Goals / Non-Goals

**Goals:**

- 将 3 个查询端点从 GET 改为 POST，前后端同步变更
- 补充缺少的 `ListGroupsRequest` / `ListMessagesRequest` 请求体验证（日期格式、roomid 非空等）
- 排查并修复消息数组未展示的问题
- 补充后端集成测试覆盖 POST 端点
- 补充前端组件测试

**Non-Goals:**

- 不修改数据采集逻辑（scheduler/chat_sync/）
- 不修改数据库表结构或模型
- 不涉及图片下载或预览功能
- 不解耦 JSON 字段分页（保留内存切片模式）
- 不修改前端根目录红线外的文件

## Data Sources & Interfaces

### 当前接口（GET，需修改）

| 端点 | 当前方法 | 当前参数（Query） | 响应 |
|------|---------|------------------|------|
| `/chat-records/groups` | GET | `collect_date?`, `page`, `page_size` | `{ items, page, page_size, total }` |
| `/chat-records/messages` | GET | `collect_date`, `roomid`, `page`, `page_size` | `ListMessagesResponse` |
| `/chat-records/dates` | GET | 无 | `string[]` |

### 目标接口（POST）

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/chat-records/groups` | POST | `ListGroupsRequest { collect_date?, page?, page_size? }` | `{ items, page, page_size, total }` |
| `/chat-records/messages` | POST | `ListMessagesRequest { collect_date, roomid, page?, page_size? }` | `ListMessagesResponse` |
| `/chat-records/dates` | POST | 空 body | `string[]` |

### 前端 API 调用（需修改）

| 函数 | 当前 | 目标 |
|------|------|------|
| `listAvailableDates()` | `request.get('/chat-records/dates')` | `request.post('/chat-records/dates')` |
| `listGroups(collectDate, page, pageSize)` | `request.get('/chat-records/groups', { params })` | `request.post('/chat-records/groups', data)` |
| `listMessages(collectDate, roomid, page, pageSize)` | `request.get('/chat-records/messages', { params })` | `request.post('/chat-records/messages', data)` |

## Decisions

### D1. 后端使用 Pydantic 请求体替代 Query 参数

**选择**：将 `list_groups` 和 `list_messages` 的参数注入方式从 `Query(...)` 改为请求体 Pydantic model。`list_available_dates` 使用空的 POST 请求。

**理由**：
- 已有的 `ListGroupsRequest` / `ListMessagesRequest` 定义了字段验证规则
- 添加 `page` 和 `page_size` 到请求体（当前在 Query 中）
- POST + 请求体是项目规范约定
- 避免 URL 参数长度限制和特殊字符编码问题（roomid 可能包含特殊字符）

**具体变更**：

`ListMessagesRequest` 需补充 `page` 和 `page_size` 字段：
```python
class ListMessagesRequest(CSTBaseModel):
    collect_date: str
    roomid: str
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=200)
```

`ListGroupsRequest` 需补充 `page` 和 `page_size` 字段：
```python
class ListGroupsRequest(CSTBaseModel):
    collect_date: Optional[str] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
```

### D2. 适配前端 POST 传参方式

**选择**：`request.post(url, data)` 替代 `request.get(url, { params })`。

**理由**：
- axios 的 `request.post(url, data)` 第二个参数自动作为请求体 JSON
- 响应拦截器逻辑不变，仍返回 `data` 字段
- `.then((res: any) => res ?? ...)` 解包模式不变

### D3. 消息数组未展示的排查路径

**选择**：按以下顺序排查：

1. **后端响应验证**：确认 `POST /chat-records/messages` 在数据存在时正确返回 `messages` 数组
2. **前端响应解包验证**：检查 axios 拦截器是否正确解包 `ApiResponse.data` 为 `ListMessagesResponseData`
3. **渲染条件验证**：确认 `messagesData.messages.length > 0` 在数据正常时通过
4. **补充调试日志**：在 `loadMessages()` 的 catch 和 finally 中添加 `console.warn` 输出 `messagesData` 的概览
5. **空数据兜底**：确保后端返回的 `message_count` 和 `messages` 数组一致

**预期修复**：如果排查确认是渲染路径问题，修复可能涉及：
- 前端 `messagesData.messages` 的响应式更新时机
- `NEmpty` 组件的 `v-else` 条件与 `v-if` 的配合

### D4. 补充测试

**选择**：为 POST 端点编写集成测试，覆盖：
- 正常查询（有数据）
- 空结果（无数据日期/群聊）
- 参数校验边界（缺字段、page=0、page_size 超限）

**理由**：当前 chat_record 端点无任何测试覆盖，HTTP 方法变更后必须确保正确。

## Risks / Trade-offs

- **[破坏性变更]** GET→POST 是不兼容变更，旧版前端仍发 GET 请求会 405 → **缓解**：前后端同步部署，且此功能仅运营人员使用，影响面小
- **[开发环境数据缺失]** scheduler 依赖企微 C-SDK，开发环境无法采集真实数据 → **缓解**：通过集成测试插入测试数据验证端点
- **[消息数组问题不确定]** 无法 100% 确认根因，可能需要运行时调试 → **缓解**：添加调试日志，分步排查

## Migration Plan

1. 修改后端 `schemas/chat_record.py`：补充请求体分页字段
2. 修改后端 `endpoints/chat_record.py`：GET→POST + 请求体注入
3. 修改后端 `router.py`：检查路由注册（通常无需修改）
4. 修改前端 `api/modules/chat-record.ts`：GET→POST + data 传参
5. 排查并修复消息数组展示问题（`ChatRecordView.vue`）
6. 编写后端集成测试
7. 运行后端 pytest 验证通过
8. 运行前端 vitest 验证通过
