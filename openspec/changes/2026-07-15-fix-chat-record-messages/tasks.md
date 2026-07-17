# Implementation Tasks

> 实现顺序：schema → endpoint → 前端 API → 前端展示修复 → 测试 → 质量检查
> 每个任务完成后用已验证的命令校验对应文件。

## 阶段 1：后端 Schema 补充

- [ ] 1.1 修改 `app/schemas/chat_record.py`：
  - `ListGroupsRequest` 补充 `page`（int, default=1, ge=1）和 `page_size`（int, default=20, ge=1, le=200）字段
  - `ListMessagesRequest` 补充 `page`（int, default=1, ge=1）和 `page_size`（int, default=50, ge=1, le=200）字段
  - 验证：`cd backend && .venv/bin/python3 -c "from app.schemas.chat_record import ListGroupsRequest, ListMessagesRequest; print('OK')"`

## 阶段 2：后端端点 HTTP 方法变更

- [ ] 2.1 修改 `app/api/endpoints/chat_record.py`：
  - `list_available_dates`：`@router.get()` → `@router.post()`，移除 `db` 和 `_current_user` 外的参数（无请求体）
  - `list_groups`：`@router.get()` → `@router.post()`，参数从 `Query(...)` 改为 `ListGroupsRequest` 请求体
  - `list_messages`：`@router.get()` → `@router.post()`，参数从 `Query(...)` 改为 `ListMessagesRequest` 请求体
  - 验证：`cd backend && .venv/bin/python3 -c "from app.api.endpoints.chat_record import router; print('OK')"`

## 阶段 3：前端 API 方法变更

- [ ] 3.1 修改 `src/api/modules/chat-record.ts`：
  - `listAvailableDates()`：`request.get()` → `request.post()`
  - `listGroups()`：`request.get(url, { params })` → `request.post(url, data)`，构建请求体对象
  - `listMessages()`：`request.get(url, { params })` → `request.post(url, data)`，构建请求体对象

## 阶段 4：消息数组展示排查与修复

- [ ] 4.1 审查 `ChatRecordView.vue` 的消息加载和渲染逻辑：
  - 确认 `loadMessages()` 在异步完成后正确赋值 `messagesData`
  - 确认 `messagesData.messages` 的类型和结构匹配后端响应
  - 确认 `v-if="messagesData && messagesData.messages.length > 0"` 条件正确
  - 如有问题，修复渲染逻辑（可能涉及响应式更新时序、空数组判断等）
- [ ] 4.2 在 `loadMessages()` 的 catch 和 finally 块中添加 `console.warn` 调试日志（可选：部署后移除）

## 阶段 5：测试

- [ ] 5.1 为后端 chat_record 端点编写集成测试 `tests/integration/test_chat_record.py`：
  - 测试 `POST /chat-records/dates` 返回日期列表
  - 测试 `POST /chat-records/groups` 分页查询（有数据/无数据）
  - 测试 `POST /chat-records/messages` 按日期+群查询（正常/空结果）
  - 测试参数校验（page=0 应 422、page_size 超限应 422）
  - 验证：`cd backend && .venv/bin/python3 -m pytest tests/integration/test_chat_record.py -v`
- [ ] 5.2 （可选）为前端 `ChatRecordView.vue` 补充 vitest 组件测试

## 阶段 6：质量检查

- [ ] 6.1 执行 `cd backend && ruff format app/` 格式化后端代码
- [ ] 6.2 执行 `cd backend && ruff check app/` 确保零警告
- [ ] 6.3 执行 `cd backend && .venv/bin/python3 -m pytest` 全部后端测试通过
- [ ] 6.4 执行 `cd frontend && npx vitest run` 全部前端测试通过
