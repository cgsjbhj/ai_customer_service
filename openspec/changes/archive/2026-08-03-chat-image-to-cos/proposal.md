## Why

聊天记录里的图片消息，当前是**「采不到、存不下、看不到」三断**：

1. **采不到 / 存不下**：采集链路只把 `sdkfileid` 字符串存进 `chat_record_days.messages_json`，**图片二进制从未下载**。而企微会话存档的 `sdkfileid` 有 **~3 天有效期**，过期永久失效——`daily_chat_sync` 采的是昨天数据（还剩 2 天余量），**必须在采集时同步下载**，否则一旦错过窗口，历史图片永久丢失、无法回溯。
2. **看不到**：即便存了图，后端 `/chat-records/messages` 的响应 schema `ChatMessageItem` 也**没有 `image_url` 字段**——读取端点不透传；前端 `ChatRecordView` 对 image 消息只渲染「【图片】」占位，没有图片元素分支。存了等于没存。

现状是"万事俱备只欠打通"：`daily_chat_sync` 已采到 image 消息元数据（含 `sdkfileid`/`md5sum`），`utils/cos_uploader.py` 的 `upload_bytes` 已就绪，`file_records` 资产台账（`knowledge-import-via-cos` 已落地并归档）+ COS download/delete 已就位，但「下载 → 存储 → 读取透传 → 前端展示」这条链从未打通；且 `SDKManager` 只绑定了企微 C-SDK 的 `GetChatData`/`DecryptData`，**媒体下载能力 `GetMediaData` 尚未绑定**。

本 change **端到端**打通这条链：采集时同步下载图片入 COS（复用 `file_records` 台账的 `ref_count` 引用计数与归零清理——跨天/跨群共享的图，最后一条引用消失才删 COS），读取端点透传 `image_url`/`file_record_id`，前端 `NImage` 渲染缩略图 + 全屏预览。

## What Changes

- **`SDKManager` 绑定企微 C-SDK 的 `GetMediaData`**：补 `MediaData_t` 结构体 + `NewMediaData`/`FreeMediaData` 函数绑定 + **512KB 分片下载循环**（每片 ≤512KB，`outindexbuf` 续传，`is_finish` 判完），返回完整图片 `bytes`。根目录 `lib/tool_testSdk.cpp`（type=2）已证实该能力存在。
- **`daily_chat_sync` 采集时同步下载图片（方案 A）**：对每条 image 消息，下载 → 以企微自带 `md5sum` 去重 → `upload_bytes` 到 COS → **回填 `messages_json` 该消息项**（`file_record_id` + `image_url`）。下载失败/过期不中断采集主流程。
- **`MessageDecryptor._format` 扩展**：提取 image 消息的 `md5sum`、`filesize`（当前只提取了 `sdkfileid`）。
- **复用 `file_records` 台账**：聊天图片以 `upload_source=2`（聊天图片采集）/ `business_module="chat-image"` 登记；`ref_count` 语义 = 引用该图的消息条数（采集 +1 / 删 `chat_record_days` 行 -N）；归零复用现成 `cleanup_if_zero`（物理删 COS + 物理删 file_record）。
- **新增 scheduler 30 天清理 job**（复用 `deployment-backend-scheduler` 进程）：物理删 `collect_date < today-30` 的 `chat_record_days` 行；删前解析 `messages_json`，对每个图片 `file_record_id` 按引用次数联动 `ref_count -= N`，归零触发清理。
- **新增 backfill 脚本**（`backend/scripts/`，线下手动跑）：与采集主流程**共用同一下载核心 service 函数**。双重用途：① 在真实 `sdkfileid` 上验证下载链路；② 抢救"下载逻辑上线前、≤3 天空窗期"的图片。**>3 天的历史图 `sdkfileid` 已失效，脚本无法救回**（企微硬限制）。
- **后端读取端点透传图片字段**：`ChatMessageItem` schema 新增 `image_url`、`file_record_id`（均 `Optional`）；`/chat-records/messages` 构造响应时从 `messages_json` 透传。纯字段透传，无新端点、无 DB 迁移。
- **前端聊天记录图片展示**：`ChatRecordView`「发送内容」列对 `msgtype === 'image'` 且 `image_url` 非空的消息用 Naive UI `NImage` 渲染**缩略图 + 点击全屏预览**（`NImageGroup` 同群连续翻阅）；`image_url` 为空保留「【图片】」占位。
- **Non-Goals**：OCR / 多模态图片理解（后续 change；本次仅透传 `file_record_id` 为其预留）；`voice`/`video`/`file`/`emotion` 等其他媒体类型（本次仅 `image`）；聊天记录视图重构为聊天气泡时间线（保持现有 `NDataTable` 表格）；图片压缩 / 缩略图变体生成（COS 原图直读）；预签名 URL、CDN、COS 生命周期规则；历史（>3 天）已过期图片回溯（企微硬限制）。

## Capabilities

### New Capabilities

- `chat-record-view`: 聊天记录前端视图（`ChatRecordView`）的图片展示契约——image 消息缩略图渲染、点击全屏预览、`image_url` 缺失时的占位行为。项目首个前端展示能力契约。

### Modified Capabilities

- `chat-record-sync`: 采集时下载 image 消息图片二进制（`GetMediaData`）并回填 `messages_json`（`file_record_id` + `image_url`）；新增 30 天清理 job 物理删过期 `chat_record_days` 行并联动文件资产清理；**读取端点 `/chat-records/messages` 的 `ChatMessageItem` 透传 `image_url`/`file_record_id`**。
- `file-record`: 扩展支持聊天图片引用场景——`upload_source` 枚举新增 `2=聊天图片采集`、`business_module="chat-image"`；`ref_count` 语义从"关联 Knowledge 行数"泛化为"活跃引用数"，支持聊天图片的消息级引用（采集 +1 / 删 `chat_record_days` 行 -N）。

## Impact

| 类别 | 影响 |
|------|------|
| 修改 SDK 层 | `scheduler/chat_sync/sdk_wrapper.py` 新增 `GetMediaData` 绑定 + `MediaData_t` 结构体 + 分片下载方法 |
| 修改采集层 | `scheduler/chat_sync/decryptor.py`（`_format` 提取 md5sum/filesize）、`fetcher.py`/`sync_task.py`（接入下载+回填）；新增可复用图片下载 service（主流程 + backfill 共用） |
| 复用台账层 | 复用 `app/models/file_record.py`、`file_record_repository.py`（`increment_ref`/`decrement_ref_returning`）、`file_record_service.py`（`cleanup_if_zero`）；`upload_source` 枚举扩展 |
| 复用上传层 | 复用 `utils/cos_uploader.py:upload_bytes`（`content_type="image/jpeg"`），无改动 |
| 修改后端 schema | `app/schemas/chat_record.py` 的 `ChatMessageItem` 新增 `image_url`/`file_record_id`（Optional） |
| 修改后端端点 | `app/api/endpoints/chat_record.py:list_messages` 透传两字段；`list_groups`/`list_available_dates` 不动 |
| 新增清理 | `scheduler/` 新增 30 天清理 job（物理删 `chat_record_days` + 联动 `file_record` ref_count） |
| 新增脚本 | `backend/scripts/` backfill 脚本（线下手动） |
| 修改前端类型 | `frontend/src/api/modules/chat-record.ts` 的 `ChatMessageItem` 接口新增两字段 |
| 修改前端视图 | `frontend/src/views/chat-records/ChatRecordView.vue`「发送内容」列 image 分支改 `NImage` + `NImageGroup` |
| 数据库 | `messages_json` 为 JSON 字段，image 项新增键无需迁移；`file_records.upload_source` 仅语义扩展无需迁移 |
| 代码隔离 | 跨端 change，apply 分「后端组」「前端组」两组，单端隔离提交 |
| 测试约束 | macOS `.so` 不可用 → `GetMediaData` 本地无法实测，靠 backfill 脚本在 dev 库真实数据（≤3 天）上验证；分片下载靠 mock 单测 |
| 破坏性 | 无 BREAKING；`ChatMessageItem` 新增字段为 Optional，`messages_json` image 项新增键，旧消费方忽略即可 |
| 依赖 | 依赖 `knowledge-import-via-cos`（**已归档**）落地的 `file_records` 台账与 COS download/delete；无未归档 change 前置——本 change 端到端自包含 |
