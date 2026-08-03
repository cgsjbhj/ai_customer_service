## 1. 前置 gating（apply 前必须满足）

- [x] 1.1 确认 `knowledge-import-via-cos` 已归档：`file_records` 表、`cleanup_if_zero`、`FileRecordRepository.increment_ref` / `decrement_ref_returning`、COS `download_bytes` / `delete_object` 均已落地并进入 `openspec/specs/`（本 change 端到端自包含，无其他未归档 change 前置）

## 2. SDK 层：GetMediaData 绑定（后端组）

- [x] 2.1 在 `scheduler/chat_sync/sdk_wrapper.py` 参照 `lib/WeWorkFinanceSdk_C.h` 定义 `MediaData_t` ctypes 结构体（`data` / `data_len` / `is_finish` / `outindexbuf` 等字段）
- [x] 2.2 `_bind_functions` 绑定 `NewMediaData` / `FreeMediaData` / `GetMediaData` 的 `restype` / `argtypes`
- [x] 2.3 实现 `get_media_data(sdkfileid) -> bytes`：512KB 分片循环（`outindexbuf` 续传、`is_finish` 判完、累积 `bytes`、`FreeMediaData` 释放），同步调用经 `asyncio.to_thread` 隔离
- [x] 2.4 复用现有 macOS `.so` 降级路径（`load()` 失败时 `is_available=False`，采集跳过）
- [x] 2.5 单测 `tests/unit/test_sdk_wrapper_media.py`：mock C 函数验证分片累积逻辑（本地无 `.so` 可跑）

## 3. 解密层：提取图片元数据（后端组）

- [x] 3.1 `MessageDecryptor._format` 与 `extract_*` 扩展：提取 image 消息的 `md5sum` / `filesize`，写入格式化 dict（供去重与登记）
- [x] 3.2 单测：验证 image 消息格式化输出含 `md5sum` / `filesize`，text 消息输出不受影响

## 4. 核心下载 service（后端组，主流程 + backfill 共用）

- [x] 4.1 新增 `app/services/chat_image_service.py`：`sync_chat_image(msg) -> Optional[dict]`
- [x] 4.2 流程：`get_media_data` 下载 → `find_by_md5(md5sum)` 去重 → 命中 `increment_ref(+1)` / 未命中 `upload_bytes` + `insert file_record`（`ref_count=1`、`upload_source=2`、`business_module="chat-image"`、`upload_status=3`）→ 返回 `{file_record_id, image_url}`
- [x] 4.3 下载与上传（网络 IO）在 DB 事务外执行；`ref_count += 1` 在 DB 事务内
- [x] 4.4 `sdkfileid` 过期 / 下载 / 上传失败 `try/except` 返回 `None`（不抛出）
- [x] 4.5 单测：mock SDK + COS + repo，验证首次登记 / 复用 `+1` / 失败返 `None` 三条路径

## 5. 采集层接入（后端组）

- [x] 5.1 `daily_chat_sync`（`persister` 或 `sync_task`）对 image 消息调用 `sync_chat_image`，将返回的 `file_record_id` / `image_url` 回填到 `messages_json` 对应消息项
- [x] 5.2 返回 `None` 时跳过回填，继续处理该批次其余消息
- [x] 5.3 集成测试：采集含 image 消息的批次，验证 `messages_json` 回填 + `file_records` 登记 + `ref_count`

## 6. 后端读取端点透传图片字段（后端组）

- [x] 6.1 `app/schemas/chat_record.py` 的 `ChatMessageItem` 新增 `image_url: Optional[str] = None` 与 `file_record_id: Optional[int] = None`
- [x] 6.2 `app/api/endpoints/chat_record.py:list_messages` 构造 `ChatMessageItem` 时透传 `m.get("image_url")` / `m.get("file_record_id")`；`list_groups` / `list_available_dates` 不动
- [x] 6.3 `tests/integration/test_chat_record.py` 补用例：① image 消息透传两字段；② 历史无图消息两字段为 `None`；③ text 消息两字段为 `None`
- [x] 6.4 `ruff format . && ruff check .` 无错误；`cd backend && .venv/bin/python -m pytest` 通过

## 7. 30 天清理 job（后端组）

- [x] 7.1 `ChatRecordRepository` 新增 `list_expired_before(threshold_date)` 与 `physical_delete_by_id`
- [x] 7.2 `scheduler` 新增清理 job：解析 `messages_json` 按 `file_record_id` 计数 → 同事务物理删 `chat_record_days` 行 + `ref_count -= N`（`RETURNING`）→ commit 后对 `<=0` 者调 `cleanup_if_zero`
- [x] 7.3 注册到 `deployment-backend-scheduler` 每日定时（排在 `daily_chat_sync` 之后）
- [x] 7.4 集成测试：过期含图行清理 + 归零删 COS / 跨行共享图删一行后保留 / 无图行直接删 / 物理删而非逻辑删

## 8. backfill 脚本（后端组，线下手动）

- [x] 8.1 新增 `backend/scripts/backfill_chat_images.py`：扫所有 `chat_record_days.messages_json` 中无 `file_record_id` 的 image 项
- [x] 8.2 复用 `sync_chat_image`；`msgtime` 超 3 天的跳过（可选在该消息项标记 `image_status=expired`）
- [ ] 8.3 在 dev 库 ≤3 天真实数据上手动跑通「下载 → 上传 COS → 回填」端到端

## 9. 前端类型与图片渲染（前端组）

- [x] 9.1 `frontend/src/api/modules/chat-record.ts` 的 `ChatMessageItem` 接口新增 `image_url?: string | null`、`file_record_id?: number | null`
- [x] 9.2 `frontend/src/views/chat-records/ChatRecordView.vue` 的「发送内容」列 `render`：`msgtype === 'image'` 且 `image_url` 非空 → `h(NImage, { src: image_url, objectFit: 'cover', width, height, previewEnabled: true })`；否则保留 `row.content || '【图片】'` 占位
- [x] 9.3 在消息弹窗（`NModal`）模板层用 `NImageGroup` 包裹 `NDataTable`，使同群图片预览态可连续翻阅（验证 render 函数内 `NImage` 能被外层 group 接管）
- [x] 9.4 `frontend/tests/unit/` 补 `ChatRecordView` 渲染单测：① 有 `image_url` 渲染 `NImage`；② `image_url` 空回退「【图片】」；③ text 消息不受影响
- [x] 9.5 `frontend/tests/e2e/` 补 Playwright 场景：打开含图群的消息弹窗 → 缩略图可见 → 点击进入全屏预览
- [x] 9.6 `yarn lint && yarn type-check && yarn format`；`cd frontend && npx vitest run` 通过

## 10. 回归与联调

- [x] 10.1 后端既有 `chat_record` 集成测试全过；`cd backend && .venv/bin/python -m pytest` 覆盖率 81%（11 既有 wecom+kb_repo 失败归另一个 change，本 change 零新增）
- [x] 10.2 前端既有 vitest 全过
- [x] 10.3 回归 `knowledge-import-via-cos` 既有测试：`ref_count` 语义泛化后知识库 `+N`/`-1` 场景不破坏
- [x] 10.4 跨端契约联调：后端透传的 `image_url` / `file_record_id` 与前端 TS 类型、渲染消费完全对齐（字段名 / 类型 / 空值语义一致）
- [x] 10.5 新文件带项目注释头 + Sphinx 文档字符串 + `typing` 类型注解（后端）；前端遵循 Vue3 / TS 规范
