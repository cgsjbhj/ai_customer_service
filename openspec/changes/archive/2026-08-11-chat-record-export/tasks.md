# Implementation Tasks

> 范围：当日全部群全部消息导出为 xlsx。后端/前端严格隔离，分 5 组推进，每组含可验证的测试任务。
> 实现遵循 `specs/chat-record-export/spec.md`（行为契约）与 `design.md`（技术决策）。

## 1. 后端 schema 与 repository

- [x] 1.1 在 `app/schemas/chat_record.py` 新增 `ChatRecordExportRequest`（`collect_date: str`，空串语义由端点处理）与 `ChatRecordExportResponse`（`filename: str`、`content_base64: str`），字段对齐既有 `TimeoutConversationExportRequest/Response`。
- [x] 1.2 在 `app/repositories/chat_record.py` 新增 `list_all_by_date(collect_date) -> List[ChatRecordDay]`：按 `collect_date` 全量查询、`order_by(roomid.asc())`，不过滤 `CollectionTracker`。
- [x] 1.3 为 `list_all_by_date` 补 repository 单测：多群按 roomid 排序、空结果返回空列表、不同日期互不串。

## 2. 后端导出 service

- [x] 2.1 新建 `app/services/chat_record_export.py`，实现 `build_chat_record_xlsx(rows: List[ChatRecordDay]) -> bytes`：平铺全部 `messages_json`，序号跨群连续递增；7 列表头（蓝底白字，复刻 `chat_analysis_export._HEADER_FILL`）；按 design Decision 4 格式化各列（群名/发送人空值回退与 `-` 占位；sender_type 枚举转中文；image 填 image_url，null 填 `-`；非 image 填 content，空留空串）。
- [x] 2.2 消息时间 SHALL 用 `YYYY-MM-DD HH:MM:SS` 格式（design Decision 5），MUST NOT 误用 `chat_analysis_export` 的 `MM-DD` 版本；实现本地格式化或抽取公共，由实现方判断。
- [x] 2.3 同文件实现 `export_chat_records(db, collect_date) -> Tuple[str, str]`：调 `list_all_by_date` → `build_chat_record_xlsx` → `base64.b64encode`，返回 `(filename=f"chat_records_{collect_date}.xlsx", content_base64)`。
- [x] 2.4 为 service 补单测：空数据仅表头无数据行；多群序号跨群连续；image 消息填 url、url 为 null 填 `-`；sender_type 1/2/3/其他 转中文；发送人名称为空回退发送人 ID；msgtime 格式为 `YYYY-MM-DD HH:MM:SS`。

## 3. 后端导出端点

- [x] 3.1 在 `app/api/endpoints/chat_record.py` 新增 `POST /chat-records/export`：解析 `ChatRecordExportRequest`（`collect_date` 空串默认前一天，复刻 `list_groups` 语义）→ 调 `export_chat_records` → `success(data=ChatRecordExportResponse(...))`；受 `get_current_user` 鉴权保护。
- [x] 3.2 在 `tests/integration/test_chat_record_api.py` 补集成测试：返回 `{filename, content_base64}` 且 base64 可解码为合法 xlsx；当日无数据仅表头仍 code=0；`collect_date` 为空默认前一天；鉴权缺失拒绝。

## 4. 前端 API 与按钮

- [x] 4.1 在 `src/api/modules/chat-record.ts` 新增 `ChatRecordExportData` 类型（`filename: string`、`content_base64: string`）与 `exportChatRecords(collectDate: string)` 函数，签名/返回对齐既有 `exportTimeoutConversations`。
- [x] 4.2 在 `src/views/chat-records/ChatRecordView.vue` 群聊列表上方新增「导出当日记录」`NButton`：未选日期 `disabled`；点击以选中日期 ISO 调 `exportChatRecords`；导出中 `loading` 且禁重复点击；下载复用既有 base64→Blob→a.download 模式（与超时会话/Markdown 下载一致）。
- [x] 4.3 为前端补 vitest：未选日期按钮禁用；导出成功触发下载（mock `exportChatRecords`）；导出中 loading 态。

## 5. 全量回归与质量门

- [x] 5.1 后端：`cd backend && .venv/bin/python3 -m pytest` 全量通过（无新增失败，已知基线失败除外）。
- [x] 5.2 前端：`cd frontend && npx vitest run` 全量通过。
- [x] 5.3 后端 `ruff format . && ruff check .`、前端 `prettier --write . && eslint .` 无错误无警告。
- [x] 5.4 端到端手测：选定有数据日期 → 点「导出当日记录」→ 下载的 xlsx 列序、群名、发送人类型中文、image 下载地址、消息时间格式均符合 spec。
