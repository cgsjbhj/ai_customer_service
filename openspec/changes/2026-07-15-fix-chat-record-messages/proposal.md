## Why

群聊记录模块（2026-07-13-chat-record-sync）已基本完成了数据采集、后端查询接口和前端展示页面的开发，但在实际使用中发现两个问题：

### 问题 1：HTTP 方法与设计不一致

proposal.md、design.md、tasks.md 全部明确约定查询端点使用 **POST** 方法（遵循项目"必须 POST"的规则），但实际实现中三个端点全部使用了 **GET**：
- `GET /chat-records/groups` → 应为 `POST`
- `GET /chat-records/messages` → 应为 `POST`
- `GET /chat-records/dates` → 应为 `POST`

这导致前端 API 调用也使用了 `request.get()`，与项目规范不一致。

### 问题 2：聊天记录消息数组未展示

群聊记录页面的右侧消息详情区域未正确展示聊天记录消息数组。需要排查并修复以下可能性：
- 数据同步未就绪导致数据库无数据（scheduler 依赖企微 C-SDK，开发环境无法运行）
- 消息 API 响应格式与前端期望不匹配
- 前端渲染逻辑中存在类型或条件判断问题

**架构诉求**：修复 HTTP 方法以符合项目规范，并确保聊天记录消息数组能被正确展示。

## What Changes

### 1. 后端端点 HTTP 方法变更（GET → POST）

- `chat_record.py` 中三个端点的 `@router.get()` → `@router.post()`
- `list_groups` 和 `list_messages` 端点：参数从 `Query(...)` 改为请求体（使用已有的 `ListGroupsRequest` / `ListMessagesRequest` Pydantic model）
- `list_available_dates` 端点：无参数，POST body 可为空

### 2. 前端 API 调用方法变更

- `chat-record.ts` 中三个 API 函数从 `request.get()` → `request.post()`
- 参数从 `params` 改为 `data`（axios POST 请求体）
- 保持 `.then((res: any) => res ?? ...)` 的响应解包逻辑不变

### 3. 消息数组展示问题排查与修复

- 审查 `messages_json` → `ListMessagesResponse` 的序列化路径
- 验证前端 `messagesData.messages` 的解包和渲染条件
- 补充前端调试日志（console.warn）以便后续排查
- 确保后端在没有数据时返回正确的空数组响应

## Capabilities

### New Capabilities

（无新增能力，属于修正性变更）

### Modified Capabilities

- `chat-record-view`：查询端点从 GET 改为 POST，符合项目规范
- `chat-record-view`：消息数组展示逻辑验证与修复

## Impact

### 后端

- **修改**：`app/api/endpoints/chat_record.py`（3 个端点的 HTTP 方法和参数注入方式）
- **修改**：`app/schemas/chat_record.py`（可能补充请求体字段）

### 前端

- **修改**：`src/api/modules/chat-record.ts`（3 个 API 函数的方法和传参方式）
- **可能修改**：`src/views/chat-records/ChatRecordView.vue`（消息展示逻辑修复）

### 测试

- 无需新增表或迁移
- 补充后端集成测试（POST /chat-records/groups、/messages、/dates）
- 补充前端 vitest 测试

### 风险

- 低风险：HTTP 方法变更属于向后不兼容的破坏性变更，前端需同步部署
- 前端部署顺序：先部署后端（支持 POST），再部署前端（切换为 POST）
