# knowledge-base Specification

## Purpose
知识库管理系统，支持多格式文件导入（TXT/CSV/XLSX）、向量化存储、MD5 去重、分页查询、批量状态更新及逻辑删除等功能。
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

系统 SHALL 提供 `POST /knowledge/import` 端点接收文件上传。端点只做校验并发布异步任务，不阻塞等待导入完成。

#### Scenario: 上传成功返回 task_id

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传一个支持的格式文件（TXT/CSV/XLSX）并指定 `knowledge_base_id`
- **THEN** 返回 HTTP 202，包含 `task_id`（UUID）和 `message: "导入任务已提交"`
- **AND** 系统将文件保存至临时目录，并向 Redis Stream `knowledge_import:stream` 发布一条 JSON 消息

#### Scenario: 上传不支持的格式返回 400

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传 PDF/Word/图片等不支持格式的文件
- **THEN** 返回 HTTP 400，包含错误信息 `"不支持的文件类型: .pdf, 仅支持 txt, csv, xlsx"`

#### Scenario: 未认证用户返回 401

- **GIVEN** 客户端未提供认证信息
- **WHEN** 客户端调用 `POST /knowledge/import`
- **THEN** 返回 HTTP 401 Unauthorized

#### Scenario: 空文件返回 400

- **GIVEN** 客户端已通过认证
- **WHEN** 客户端上传一个空文件（0 字节）
- **THEN** 返回 HTTP 400，包含错误信息 `"文件内容为空"`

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

系统 SHALL 提供一个 Redis Stream 消费者 `handle_knowledge_import`，消费 `knowledge_import:stream` 中的任务消息。

#### Scenario: 消费者成功完成导入

- **WHEN** 消费者收到一条导入任务消息
- **THEN** 消费者执行：读取临时文件 → 策略分段 → MD5 去重 → 向量化 → 写 PG + Qdrant → 删除临时文件 → XACK
- **AND** 导入结果通过日志记录（total、success、skipped）

#### Scenario: 消费者失败后清理临时文件

- **WHEN** 消费者处理过程中抛出异常（如向量化服务不可用）
- **THEN** `finally` 块删除临时文件并 XACK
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

### Requirement: 逻辑删除

系统 SHALL 提供 `POST /knowledge/delete` 端点对知识条目做逻辑删除。

#### Scenario: 删除成功后数据不可见

- **WHEN** 客户端调用 `POST /knowledge/delete` 请求体：`{"ids": [1, 2]}`
- **THEN** 返回 `{"success": true, "affected": 2}`
- **AND** `POST /knowledge/list` 不再返回 id=1 和 id=2 的条目

