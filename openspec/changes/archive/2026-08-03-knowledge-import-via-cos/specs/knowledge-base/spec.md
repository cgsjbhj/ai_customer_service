## ADDED Requirements

### Requirement: 知识条目溯源至源文件

每条 Knowledge SHALL 记录其源 `file_record_id`（外键 → `file_records.id`），支持从知识反查源文件。迁移前已存在的历史 Knowledge 行 `file_record_id` 可为空。

#### Scenario: 导入产生知识携带 file_record_id

- **WHEN** 消费者解析某文件并新增 N 条 Knowledge
- **THEN** 每条 Knowledge 的 `file_record_id` 指向该次导入登记的 file_record

#### Scenario: 历史知识 file_record_id 可空

- **GIVEN** 迁移前已存在的 Knowledge 行
- **THEN** 其 `file_record_id` 为 NULL
- **AND** 不影响列表查询与删除操作

## MODIFIED Requirements

### Requirement: 上传导入端点

系统 SHALL 提供 `POST /knowledge/import` 端点接收文件上传。端点校验文件类型与大小后，计算文件级 `file_md5` 与 `file_size_kb`，通过 Redis 锁 `lock:file_md5:{md5}` 以内容寻址去重：命中既有 file_record 则复用 `file_key` 与 `file_record_id`，未命中则上传至腾讯云 COS 并在 `file_records` 登记一条记录（`ref_count=0`、`upload_status=已上传`、`upload_source=知识库导入`）。随后向 Redis Stream `knowledge_import:stream` 发布异步任务，载荷含 `cos_key` 与 `file_record_id`（不再含本地路径）。端点 SHALL NOT 将文件写入本地磁盘，SHALL NOT 阻塞等待导入完成。

#### Scenario: 上传新文件登记 file_record 并发布任务

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传一个支持的格式文件（TXT/CSV/XLSX）并指定 `knowledge_base_id`
- **THEN** 返回 `task_id`
- **AND** 系统上传文件至 COS，在 `file_records` 登记一条记录（`ref_count=0`、`upload_status=已上传`）
- **AND** 向 Redis Stream 发布载荷含 `cos_key` 与 `file_record_id` 的任务

#### Scenario: 上传已存在文件复用 file_record

- **GIVEN** 一个同 `file_md5` 的文件已登记过 file_record
- **WHEN** 客户端再次上传内容完全相同的文件
- **THEN** 系统不重复上传 COS，复用既有 `file_key` 与 `file_record_id`
- **AND** 发布的任务指向同一 `file_record_id`

#### Scenario: 上传不支持的格式返回 400

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传 PDF/Word/图片等不支持格式的文件
- **THEN** 返回 400，包含错误信息 `"不支持的文件类型: .pdf, 仅支持 txt, csv, xlsx"`

#### Scenario: 未认证用户返回 401

- **GIVEN** 客户端未提供认证信息
- **WHEN** 客户端调用 `POST /knowledge/import`
- **THEN** 返回 401 Unauthorized

#### Scenario: 空文件返回 400

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传一个空文件（0 字节）
- **THEN** 返回 400，包含错误信息 `"文件内容为空"`

### Requirement: 消费者处理导入任务

系统 SHALL 提供一个 Redis Stream 消费者，消费 `knowledge_import:stream` 中含 `cos_key` 与 `file_record_id` 的任务消息。消费者从 COS `download_bytes(cos_key)` 下载文件、策略分段、文本 MD5 去重、向量化、写入 PG + Qdrant，并在**同一事务**将 `file_records.ref_count` 增加实际新增的 Knowledge 条数；每条 Knowledge 记录 `file_record_id`。消费者 SHALL 按异常类型分类：COS 下载失败、向量化服务不可用等瞬时异常触发重试；文件格式错误等永久异常丢弃消息。

#### Scenario: 消费者成功完成导入并累加 ref_count

- **WHEN** 消费者收到一条含 `cos_key` 与 `file_record_id` 的导入任务消息
- **THEN** 消费者执行：`download_bytes(cos_key)` → 策略分段 → 文本 MD5 去重 → 向量化 → 写 PG + Qdrant → XACK
- **AND** 同事务 `UPDATE file_records SET ref_count = ref_count + 实际新增条数`
- **AND** 每条新增 Knowledge 记录 `file_record_id`
- **AND** 导入结果通过日志记录（total、success、skipped）

#### Scenario: 瞬时异常触发重试

- **WHEN** 消费者处理过程中抛出瞬时异常（如 COS 下载失败、向量化服务不可用）
- **THEN** 消息返回 `RETRY`，不被确认，等待重新投递
- **AND** 日志记录 error 堆栈

#### Scenario: 永久异常丢弃消息

- **WHEN** 消费者处理过程中抛出永久异常（如文件格式错误、消息契约非法）
- **THEN** 消息被丢弃并 XACK，不再重试
- **AND** 日志记录 error 堆栈

### Requirement: 删除知识条目

系统 SHALL 提供 `POST /knowledge/delete` 端点**物理删除**知识条目（`DELETE` 行），并在**同一事务**将关联 file_record 的 `ref_count` 减 1。`ref_count` 减至 `<= 0` 时，触发归零清理：抢 `lock:file_md5:{md5}` 双检后物理删除 COS 对象并物理删除 file_record；COS 删除失败则标记 `pending_delete_at` 等待 scheduler 重试（详见 `file-record` 能力）。`file_record_id` 为 NULL 的历史知识 SHALL 跳过 ref_count 联动。

#### Scenario: 删除成功后数据不可见且 ref_count 递减

- **WHEN** 客户端调用 `POST /knowledge/delete`
- **THEN** 对应知识条目被物理删除（行从 `knowledges` 表移除）
- **AND** `POST /knowledge/list` 不再返回这些条目
- **AND** 关联 file_record 的 `ref_count` 在同事务减 1

#### Scenario: 删除最后一条引用触发归零清理

- **GIVEN** 某 file_record 仅剩 1 条活跃 Knowledge 引用（`ref_count = 1`）
- **WHEN** 该条知识被删除，`ref_count` 减至 0
- **THEN** 系统抢 `lock:file_md5:{md5}` 双检确认仍为 0 后，物理删除 COS 对象
- **AND** 物理删除 file_record（`DELETE` 行）

#### Scenario: 归零清理时发现已被复用则放弃

- **GIVEN** `ref_count` 减至 0 触发清理流程
- **WHEN** 抢锁双检发现 `ref_count` 已被并发复用回升至 > 0
- **THEN** 系统不删除 COS 对象，保留 file_record 活跃
