## Why

客服运营需要把某一天所有企微群的聊天记录批量导出为表格留档/外发。当前 `ChatRecordView` 仅支持页面查看（选定日期后逐个群点开消息弹窗浏览），无法整体导出；运营复核、存档、跨团队外发时只能手工复制粘贴，效率低且易漏消息。导出能力可补齐"查看 → 留档"链路的最后一环。

## What Changes

- 新增后端导出接口 `POST /chat-records/export`：按采集日期导出该日**全部群**的**全部消息**为一个 xlsx（不分页），列固定为：序号、群名称、采集日期、发送人、发送人类型、发送内容、消息时间（`YYYY-MM-DD HH:MM:SS`）。
- 新增后端导出 service（openpyxl 生成 xlsx → base64，内嵌于统一响应），**复刻既有 `timeout-conversation-excel-export` 导出范式**，不引入新依赖或 `StreamingResponse` 特例。
- 新增后端 repository 全量查询方法 `list_all_by_date`，按采集日期取全部 `ChatRecordDay`（按 `roomid` 排序）。
- 前端 `ChatRecordView` 群聊列表页顶部新增「导出当日记录」按钮，点击触发导出接口并按 filename 触发浏览器下载，导出期间按钮 loading。

## Capabilities

### New Capabilities

- `chat-record-export`: 群聊记录按采集日期全量导出为 xlsx 的端到端能力（后端导出接口 + 列格式化规则 + 前端导出按钮）。

### Modified Capabilities

<!-- 无。chat-record-view 现有 requirements（前端 image 渲染）不变；chat-record-export 作为独立能力新增。 -->

## Impact

- **后端代码**：新增 `app/api/endpoints/chat_record.py` 导出端点、新建 `app/services/chat_record_export.py`、`app/repositories/chat_record.py` 新增 `list_all_by_date` 方法、`app/schemas/chat_record.py` 新增导出请求/响应 schema；新增 service 单测 + 端点集成测试。
- **前端代码**：`src/api/modules/chat-record.ts` 新增导出 API 函数与类型、`src/views/chat-records/ChatRecordView.vue` 新增导出按钮与 base64→Blob 下载逻辑（复用既有 Markdown/超时会话下载模式）。
- **依赖**：复用既有 openpyxl，无新三方依赖。图片下载地址（发送内容列对 image 消息）依赖 `image_url`，该字段由 `chat-image-to-cos` change 落地；未落地时图片列按占位规则填充，导出功能本身不阻塞。
- **API 契约**：新增一个 POST 端点，遵循统一 `{code, msg, data}` 响应；不修改任何既有端点。
