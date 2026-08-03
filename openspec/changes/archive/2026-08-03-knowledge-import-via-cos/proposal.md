## Why

知识库导入当前把上传文件写到 API Pod 的本地磁盘（`KNOWLEDGE_UPLOAD_DIR`），再把本地 `file_path` 通过 Redis Stream 交给消费者进程解析。但 K8s 中 API Pod 与 Consumer Pod **不共享存储**（两个 deployment 均无 volume/PVC），消费者 `open(file_path)` 在生产环境直接 `FileNotFoundError`——这条链路只有本地单机开发才碰巧能跑。

同时，当前没有任何文件级资产台账：同一份文件可被重复上传至 COS 浪费存储、解析后的原始文件无法溯源、删除知识时也无法联动清理底层文件。本次借迁移 COS 之机，引入一张带引用计数的文件资产表，把"文件"提升为一等公民。

## What Changes

- **新增 `file_records` 文件资产表**：记录 uploader / file_name / file_size_kb / file_md5 / ref_count / file_key / download_url / upload_source / upload_status / file_type / business_module / pending_delete_at 等字段，带 `CHECK (ref_count >= 0)` 约束。**物理删除**（`DELETE` 行，用户批准破例不遵循项目逻辑删除红线；`is_deleted` 字段继承 Base 保留但恒为 0、不使用）。
- **新增 `file-record` 能力**：以 `file_md5` 做内容寻址去重（Redis 分布式锁 `lock:file_md5:{md5}` TTL 180s，**不加唯一索引**）；`ref_count` 语义为「活跃引用数」= 关联的未删除 Knowledge 行数；`ref_count <= 0` 时触发归零清理。
- **改造知识库导入 API**：`UploadFile → 算 md5/size → Redis 锁去重 → upload_bytes 到 COS（命中则复用）→ 登记 file_record(ref_count=0) → 发布异步任务`，任务载荷由本地 `file_path` 改为 `cos_key + file_record_id`。**BREAKING**（内部 Stream 契约）。
- **改造知识库导入消费者**：`open(file_path)` 改为 `download_bytes(cos_key)`；解析、文本去重、写入 Knowledge 后，**同一事务** `ref_count += 实际新增条数`。
- **改造删除知识链路**：删除（物理删）Knowledge 时**同一事务** `ref_count -= 1`（`RETURNING` 取新值）；`<= 0` 时抢 `lock:file_md5:{md5}` **双检**后物理删 COS 对象 + 物理删 file_record；COS 删除失败标记 `pending_delete_at`，由 scheduler 兜底重试。
- **`Knowledge` 模型新增 `file_record_id` 外键**（溯源指针，支持从知识反查源文件）。
- **`cos_uploader` 新增两个异步方法**：`download_bytes(key)` 与 `delete_object(key)`（均经 `asyncio.to_thread` 隔离同步 SDK）。
- **scheduler 新增清理兜底 job**：扫描 `pending_delete_at` 超时未清理的记录，重试删 COS。
- **弃用本地磁盘存储**：知识库导入链路不再写 `KNOWLEDGE_UPLOAD_DIR`（配置项保留待评估，链路不再依赖）。
- **前端导入提示对齐异步契约（方案 A）**：`importKnowledge` 返回类型由错误的 `ImportResult` 修正为 `ImportTaskResponse`；前端提示由误报的「导入完成: 成功 undefined 条…」改为「导入任务已提交，后台处理中」，移除对 `result.success/skipped/failed/errors` 的引用（这些字段后端从不返回）。

## Capabilities

### New Capabilities

- `file-record`: 文件资产台账能力——`file_records` 表字段契约、`file_md5` 内容寻址去重（Redis 锁）、`ref_count` 活跃引用数语义（导入 +N / 删知识 -1）、`ref_count <= 0` 归零清理规则（物理删 COS 对象 + 物理删 file_record + scheduler 兜底）。

### Modified Capabilities

- `cos-file-upload`: 在既有 `upload_bytes` / `upload_file` 基础上，新增 `download_bytes(key) -> bytes` 与 `delete_object(key)` 两个异步方法 requirement。
- `knowledge-base`: 上传导入端点改为 COS 上传 + file_record 登记；消费者改为 `download_bytes` 解析；删除知识联动 `ref_count` 与归零清理；`Knowledge` 模型新增 `file_record_id` 字段；Stream 任务载荷契约由 `file_path` 改为 `cos_key + file_record_id`。

## Impact

| 类别 | 影响 |
|------|------|
| 新增模型 | `app/models/file_record.py`（`FileRecord`），需在 `models/__init__.py` 导入以防 autogenerate 漏表 |
| 修改模型 | `app/models/knowledge.py` 新增 `file_record_id` 外键 |
| 数据库迁移 | 新建 `file_records` 表；`knowledges` 加 `file_record_id` 列 + 外键 + 索引 |
| 新增工具方法 | `utils/cos_uploader.py` 新增 `download_bytes` / `delete_object` |
| 修改业务代码 | `app/api/endpoints/knowledge.py`（上传链路）、`app/services/knowledge_service.py`（`import_knowledge` 发任务 / `execute_import` 下载解析 + ref_count +N / `delete_knowledge` 联动 -1 与清理）、`consumer/knowledge_import_consumer.py`（契约校验改 `cos_key`） |
| 新增调度 | `scheduler/` 新增 COS 清理兜底 job |
| 配置 | 复用既有 `COS_*` 与 Redis；新增 scheduler 清理相关配置（扫描间隔/超时阈值）；`KNOWLEDGE_UPLOAD_DIR` 不再被链路使用 |
| 依赖 | 无新增（`qcloud_cos` 已在 `add-cos-file-uploader` 引入） |
| 测试 | 单测 `cos_uploader` download/delete、`FileRecord` 去重与 ref_count 维护；集成测试上传导入/删除联动/归零清理链路 |
| 前端 | `frontend/src/api/modules/knowledge.ts`（返回类型修正为 `ImportTaskResponse`）、`frontend/src/views/knowledge/KnowledgeView.vue`（导入提示文案与逻辑） |
| 破坏性 | 知识库导入 Redis Stream 任务载荷契约变更（`file_path` → `cos_key + file_record_id`），需消费者与端点同步上线 |
