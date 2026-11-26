# knowledge-base Specification

## Purpose
知识库管理系统，支持多格式文件导入（TXT/CSV/XLSX）、向量化存储、MD5 去重、分页查询、批量状态更新及物理删除（联动 file_record 引用计数归零清理）等功能。
## Requirements
### Requirement: 文件格式支持

系统 SHALL 支持三种文件格式的上传与解析：TXT（`.txt`）、CSV（`.csv`）、Excel（`.xlsx`）。新增格式只需添加新的 `KnowledgeStrategy` 实现。

`TxtStrategy` SHALL 采用 **FAQ 结构感知切分**：以严格匹配的 `问题:`（半角冒号）作为一条新知识的起点，紧随其后的 `答案:`（半角冒号）内容作为该知识的答案，直至遇到下一个 `问题:` 为止。系统 SHALL 在检测不到任何 `问题:`/`答案:` 结构时回退到通用字符切分。系统 SHALL 对超过长度阈值的答案执行二级切分，且每个子段 MUST 继承同一 `question`。

#### Scenario: 上传 TXT 文件（FAQ 配对切分）

- **GIVEN** 一个 UTF-8 编码的 TXT 文件，包含多组以 `问题:` 和 `答案:` 标记的问答对
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 每一组「问题 + 答案」配对对应一个 `TextChunk`
- **AND** 该 `TextChunk.metadata` 包含 `question`（`问题:` 后的文本）与 `answer`（`答案:` 后的文本）
- **AND** `TextChunk.text` 为完整问答拼接文本，`line_number` 为该 `问题:` 所在行号

#### Scenario: 上传 TXT 文件（答案区域内游离行归入当前答案）

- **GIVEN** 一个 TXT 文件中，某条 `答案:` 之后、下一个 `问题:` 之前存在不以 `问题:` 或 `答案:` 开头的游离行（如多行答案续行、`问：`/`答：` 变体内容等）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 这些游离行不单独成段，而是追加归入当前答案的 `answer` 字段
- **AND** 不会产生没有 `question` 的孤儿 chunk

#### Scenario: 上传 TXT 文件（非 FAQ 结构回退字符切分）

- **GIVEN** 一个 TXT 文件全文不包含任何 `问题:` 或 `答案:` 标记（如普通文章、说明书）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 系统回退到 `RecursiveCharacterTextSplitter` 按字符切分
- **AND** 返回的每个 `TextChunk.metadata` 不包含 `question`/`answer` 字段

#### Scenario: 上传 TXT 文件（超长答案二级切分）

- **GIVEN** 一个 TXT 文件中某条答案长度超过二级切分阈值
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 该 Q-A 对被切分为多个 `TextChunk`
- **AND** 每个 `TextChunk.metadata.question` 保持完整不变
- **AND** 每个 `TextChunk.metadata.answer` 为切分后的子段落
- **AND** `TextChunk.text` 为「完整 question + 子段落 answer」的拼接

#### Scenario: 上传 TXT 文件（空文件或无有效配对）

- **GIVEN** 一个 TXT 文件为空，或仅含 `问题:` 但无对应 `答案:`（反之亦然）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 返回空列表，不产生半截 chunk

#### Scenario: 上传 CSV 文件（普通模式）

- **GIVEN** 一个 CSV 文件，每行一列或多列数据
- **WHEN** 系统调用 `CsvStrategy.load_and_split()`（非问答对模式）
- **THEN** 返回的每个 `TextChunk.text` 为整行的逗号拼接值

#### Scenario: 上传 CSV 文件（问答对模式）

- **GIVEN** 一个 CSV 文件，包含 `question` 和 `answer` 两列
- **WHEN** 系统调用 `CsvStrategy.load_and_split()`（问答对模式）
- **THEN** 返回的每个 `TextChunk.metadata` 包含 `question` 和 `answer`，`text` 为 `question` 列的值

#### Scenario: 上传 Excel 文件

- **GIVEN** 一个 `.xlsx` 文件，每行一条数据
- **WHEN** 系统调用 `ExcelStrategy.load_and_split()`
- **THEN** 返回的每个 `TextChunk.text` 为当前行各列值的拼接，`line_number` 为 Excel 行号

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

### Requirement: 导入去重

系统 SHALL 在导入时对每段文本计算 MD5，同一知识库中已存在的 MD5 内容自动跳过。

#### Scenario: 重复内容被跳过

- **GIVEN** 知识库 `kb-001` 中已有 MD5 为 `abc123...` 的一条知识
- **WHEN** 上传新文件包含 MD5 相同的文本
- **THEN** 该文本被跳过（不计入成功数），最终结果中 `skipped > 0`

### Requirement: 向量化存储（纯 dense + 6 字段 payload）

系统 SHALL 对每段文本调用向量化服务（`embed_texts`）生成 dense 向量，写入 Qdrant 单 dense collection（`size=1024, distance=COSINE`）。**MUST NOT 引入 sparse / on_payload**（Qdrant 1.18 检索端不可用）。

每个 point 的 payload MUST 保持 6 字段：`knowledge_id`、`knowledge_base_id`、`file_name`、`business_module`、`status`、`uploader`。原始文本（`question`/`answer`/`original_text`）SHALL 留 PG，不进 payload。

#### Scenario: 导入后 Qdrant 含 dense 向量 + 6 字段 payload

- **GIVEN** 上传并成功导入一个含 5 条 FAQ 的 TXT 文件
- **THEN** Qdrant 集合存在 5 个 point
- **AND** 每个 point 的 payload 含 6 字段（`knowledge_id`/`knowledge_base_id`/`file_name`/`business_module`/`status`/`uploader`），**不**含 `question`/`answer`/`original_text`/`keywords`
- **AND** 集合仅配置 dense（1024 维 cosine），无 sparse

#### Scenario: 检索后用共享 id 回查 PG 取文本

- **GIVEN** Qdrant point 的 `id` 与 PG `knowledges.id` 共享（应用层关联）
- **WHEN** 检索返回 top3 的 id
- **THEN** 系统用 `SELECT question, answer FROM knowledges WHERE id IN (...)` 回查 PG 拼 context
- **AND** 回查为 `None`（记录已物理删除的悬空 point）的 id 被过滤，不进 context

> 关键词检索（keyword 路）不经 Qdrant，由 PG jieba 词级 ILIKE 承担，详见 `knowledge-rag-retrieval` spec。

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

### Requirement: 分页查询

系统 SHALL 提供 `POST /knowledge/list` 端点支持分页查询知识条目。

#### Scenario: 按知识库 ID 查询

- **GIVEN** 知识库 `kb-001` 有 20 条知识
- **WHEN** 客户端调用 `POST /knowledge/list` 请求体：`{"knowledge_base_id": "kb-001", "page": 1, "page_size": 10}`
- **THEN** 返回 `{"items": [...10 条...], "total": 20, "page": 1}`

#### Scenario: 按状态筛选

- **WHEN** 客户端调用 `POST /knowledge/list` 请求体包含 `"status": 1`
- **THEN** 仅返回 `status=1`（启用）的知识条目

#### Scenario: 请求参数校验

- **WHEN** `page` 小于 1 或 `page_size` 大于 100
- **THEN** 返回 422 校验错误

### Requirement: 批量更新状态

系统 SHALL 提供 `POST /knowledge/set-status` 端点批量启用/禁用知识条目。

#### Scenario: 批量禁用成功

- **WHEN** 客户端调用 `POST /knowledge/set-status` 请求体：`{"ids": [1, 2, 3], "status": 0}`
- **THEN** 返回 `{"success": true, "affected": 3}`，数据库中对应 3 条知识的 status 字段变为 0

#### Scenario: 部分 ID 不存在

- **WHEN** 客户端调用包含不存在的 ID
- **THEN** `affected` 返回实际更新的条数（不报错）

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

### Requirement: 知识条目溯源至源文件

每条 Knowledge SHALL 记录其源 `file_record_id`（外键 → `file_records.id`），支持从知识反查源文件。迁移前已存在的历史 Knowledge 行 `file_record_id` 可为空。

#### Scenario: 导入产生知识携带 file_record_id

- **WHEN** 消费者解析某文件并新增 N 条 Knowledge
- **THEN** 每条 Knowledge 的 `file_record_id` 指向该次导入登记的 file_record

#### Scenario: 历史知识 file_record_id 可空

- **GIVEN** 迁移前已存在的 Knowledge 行
- **THEN** 其 `file_record_id` 为 NULL
- **AND** 不影响列表查询与删除操作

### Requirement: 手工新增 QA 条目

系统 SHALL 提供 `POST /knowledge/create` 端点（受登录态保护），支持不经过文件导入、单条录入问答对。

错误表达约定（项目统一契约，2026-11 确认维持现状）：业务失败 SHALL 以统一响应体非 0 业务码 + `msg` 提示表达（参数/重复/互斥类 `1001`、资源不存在 `1004`）；`AppException` 携带的 HTTP 状态沿用全局异常处理器既有默认（当前 500），不以 4xx 表达业务失败。HTTP 401 仅表示未认证；HTTP 422 仅表示请求结构无法解析（缺字段/类型错误）。

请求字段：`question`、`answer`、`knowledge_base_id` 必填（strip 后非空），`business_module` 可选（默认空串）。

长度上限：`question` SHALL ≤ 500 字符，`answer` SHALL ≤ 5000 字符（超限返回业务错误；上限值参照既有 FAQ 导入策略的答案切分阈值量级制定，可在实现评审时调整）。

数据约定：
- `original_text` SHALL 按 `question + "\n" + answer` 拼接生成（与 FAQ 文件导入产物同构，保证向量、去重与 keyword 检索行为一致）
- `content_md5` SHALL 对拼接后的 `original_text` 计算
- 溯源字段 SHALL 以占位值标识手工来源：`file_name` 为「手工录入」、`file_type` 为 `qa`、`upload_source` 为 `2`、不关联源文件记录（`file_record_id` 为空）
- 新条目初始 `status=1`（启用）、`recall_count=0`、`hotness=0`

写入行为：
- 端点 SHALL 同步完成：向量化 → PG 落库 → Qdrant 写入（point id 与 PG 行 id 一致，payload 遵循既有 6 字段约束）
- 内容查重：`content_md5` 命中既有条目时 SHALL 返回业务错误（明确提示内容重复），不得静默跳过
- 并发防护：相同内容的并发请求 SHALL 经分布式短锁串行化；抢锁失败 SHALL 返回「稍后重试」类业务错误

#### Scenario: 成功新增 QA 并完成双写

- **WHEN** 已登录用户调用 `POST /knowledge/create`，请求体 `{"question": "如何开发票", "answer": "进入订单详情点击开票", "knowledge_base_id": "default"}`
- **THEN** 返回 `code=0` 与新建条目（含新分配的 `id`，`original_text` 为两行拼接文本）
- **AND** PG 新行 `file_name="手工录入"`、`file_type="qa"`、`upload_source=2`、`file_record_id` 为空、`status=1`
- **AND** Qdrant 存在以该 `id` 为 point id 的向量，payload 含 6 字段且不含问答原文

#### Scenario: 问题或回答为空返回业务错误

- **WHEN** 请求体 `question` 或 `answer` strip 后为空
- **THEN** 返回业务错误码与「不能为空」类提示，不产生任何写入

#### Scenario: 超过长度上限返回业务错误

- **WHEN** `question` 超过 500 字符或 `answer` 超过 5000 字符
- **THEN** 返回业务错误码与「超长」类提示，不产生任何写入

#### Scenario: 内容与既有知识重复返回业务错误

- **WHEN** 拼接后的 `original_text` 计算出的 `content_md5` 已存在于库中（无论既有条目来自文件导入还是手工新增）
- **THEN** 返回业务错误码与「内容重复」类提示，不产生任何写入

#### Scenario: 并发同内容请求被短锁拦截

- **WHEN** 两个请求并发提交内容完全相同的 QA
- **THEN** 先抢到锁的请求正常处理；后到者在锁被持有期间到达时返回「处理中，请稍后重试」类业务错误

#### Scenario: 未认证用户返回 401

- **WHEN** 未携带有效登录态调用 `POST /knowledge/create`
- **THEN** 返回 401，不产生任何写入

### Requirement: 单条编辑知识（QA/纯文本双形态）

`POST /knowledge/update` SHALL 支持两种文本编辑形态，二者互斥：

- **QA 形态**：`question` 与 `answer` 必须同时传入且 strip 后均非空；系统 SHALL 以二者重拼 `original_text`、重算 `content_md5` 与 `content_size`，并重新向量化同步 Qdrant
- **纯文本形态**：仅传 `original_text`（既有行为保持不变），同样触发内容指纹重算与重新向量化

约束：
- `question`/`answer` 与 `original_text` 同时出现在请求中时 SHALL 返回业务错误
- QA 形态下 `question`/`answer` 的长度上限与新增一致（500/5000 字符），超限返回业务错误
- 编辑查重：文本变更后计算出的 `content_md5` 与**其他**条目重复时 SHALL 返回业务错误；与自身比对（内容未改、仅调整元数据）SHALL 不视为重复
- `status`、`business_module`、`hotness` 的编辑行为不受本变更影响

#### Scenario: QA 形态编辑成功并重向量化

- **WHEN** 已登录用户对一条 QA 型知识调用 `POST /knowledge/update`，请求体 `{"id": 1, "question": "改后的问题", "answer": "改后的回答"}`
- **THEN** 返回 `code=0` 与更新后条目，`original_text` 为新拼接文本、`content_md5`/`content_size` 已重算
- **AND** Qdrant 对应 point 的向量已按新文本更新

#### Scenario: QA 形态字段不完整返回业务错误

- **WHEN** 请求仅传 `question` 未传 `answer`（或反之），或任一 strip 后为空
- **THEN** 返回非 0 业务码与明确提示，条目保持原状

#### Scenario: 双形态参数同时出现返回业务错误

- **WHEN** 请求同时携带 `original_text` 与 `question`/`answer` 任一字段
- **THEN** 返回非 0 业务码与「互斥」类提示，条目保持原状

#### Scenario: 编辑后内容撞重复返回业务错误

- **WHEN** 编辑产生的 `content_md5` 与另一条知识（id 不同）一致
- **THEN** 返回业务错误码与「内容重复」类提示，条目保持原状

#### Scenario: 仅改元数据不触发查重误报

- **WHEN** 请求只修改 `hotness`（或 `business_module`/`status`），文本字段不传
- **THEN** 更新成功，不因自身既有 `content_md5` 报重复

#### Scenario: 纯文本形态编辑行为保持不变

- **WHEN** 对一条纯文本型知识（question/answer 均为空）仅传 `original_text` 编辑
- **THEN** 行为与既有实现一致：指纹重算、重新向量化、返回更新后条目

