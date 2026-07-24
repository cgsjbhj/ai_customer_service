# Implementation Tasks

## 阶段 1：后端变更

- [x] 1.1 `app/api/endpoints/chat_record.py` — `list_groups` 中 collect_date 为空时默认使用前一天的日期
- [x] 1.2 `app/schemas/chat_record.py` — `ListGroupsRequest` 中 page_size 限定可选值 [10, 20, 50, 100]

## 阶段 2：全局分页组件

- [x] 2.1 `frontend/src/components/common/Pagination.vue` — 创建全局共用分页组件（page/pageSize/total/onChange，pageSize 选项 [10,20,50,100]）
- [x] 2.2 `frontend/src/views/chat-records/ChatRecordView.vue` — 将群聊列表和消息列表的分页替换为共用 GPagination 组件

## 阶段 3：群聊列表改造

- [x] 3.1 `frontend/src/views/chat-records/ChatRecordView.vue` — 左侧群聊表格列改为：群名称、消息数、操作列（查看按钮）
- [x] 3.2 `frontend/src/views/chat-records/ChatRecordView.vue` — 点击「查看」按钮弹窗 NModal，展示全部消息（不分页，弹窗内滚动）
- [x] 3.3 `frontend/src/views/chat-records/ChatRecordView.vue` — NModal 内用 NDataTable 表格展示消息：from_user（发送人）、content（发送内容）、msgtime（消息时间 yyyy-mm-dd hh:mm:ss）

## 阶段 4：质量检查

- [x] 4.1 执行 `cd frontend && npx vitest run` — 12/12 通过
- [x] 4.2 执行 `cd backend && .venv/bin/python3 -m pytest` — 178/178 通过
