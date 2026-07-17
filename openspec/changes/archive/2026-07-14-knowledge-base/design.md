## Context

`GMCustomerService` 是一个 AI 客服系统，后端为 FastAPI + SQLAlchemy async + LangGraph，使用向量数据库 Qdrant 做语义检索。知识库是 RAG 流程的核心数据源——运营人员上传知识文件后，系统需要解析并向量化存储，供后续问答检索使用。

**当前状态**：
- 项目已有 Qdrant 依赖并配置了集合名称（`settings.QDRANT_COLLECTION`）。
- 尚无知识库相关的 ORM 模型、API 端点或文件解析逻辑。
- 尚未实现 Qdrant 集合的初始化创建（需在首次启动时自动创建）。
- 文件上传后的向量化导入是纯同步的，可能阻塞 HTTP 请求。

**设计原则**：
1. **异步导入**：文件解析和向量化由消费者进程在后台完成，API 只做校验和任务分发。
2. **策略模式**：不同文件格式采用不同解析策略，新增格式只需新增策略类。
3. **内容去重**：基于内容 MD5 自动跳过重复条目。
4. **继承规范**：模型继承 `BaseModelMixin`，端点使用全 POST，新增文件在对应模块的 `__init__.py` 注册。

## Goals / Non-Goals

**Goals:**

- 新建 `knowledges` 表，支持知识条目的持久化存储与管理。
- 实现 TXT / CSV / Excel 三种文件格式的解析策略。
- 为每个 chunk 计算 MD5，自动去重。
- 向量化并通过 Qdrant 存储，payload 携带完整元数据以支持过滤检索。
- API 端点负责上传校验 → 保存临时文件 → 发布异步任务 → 返回 `task_id`。
- 消费者从 Redis Stream 消费导入任务，执行完整导入流程。
- 启动时自动检查并创建 Qdrant 集合（768 维，Cosine 距离）。
- 现有后端 185+ 测试全部通过。

**Non-Goals:**

- 不实现知识库的全文搜索（ES）——语义检索由 Qdrant 承担。
- 不实现知识库的编辑/更新——仅支持导入、启用/禁用、删除。
- 不支持 Word / PDF / Markdown 等格式（可后续扩展）。
- 不实现前端页面——属于独立 change。
- 不涉及 Dockerfile 修改。

## Data Sources & Interfaces

### 接口 1：Qdrant 向量存储

- **用途**：存储知识条目的向量表示，支持语义检索
- **集合配置**：768 维向量（`text-embedding-ada-002`），Cosine 距离度量
- **Payload 索引字段**：
  - `knowledge_id` (integer) — 知识条目 ID
  - `knowledge_base_id` (keyword) — 知识库 ID
  - `file_name` (keyword) — 原始文件名
  - `business_module` (keyword) — 业务模块
  - `status` (integer) — 状态（1=启用, 0=禁用）
  - `uploader` (keyword) — 上传者

### 接口 2：Redis Stream 异步任务

- **Stream**：`knowledge_import:stream`
- **Consumer Group**：`knowledge_import:group`
- **Consumer Name**：`knowledge-import-consumer-{hostname}`
- **消息格式**（JSON）：
  ```json
  {
    "task_id": "uuid",
    "file_path": "/tmp/knowledge_import/xxx.csv",
    "file_name": "产品FAQ.csv",
    "uploader": "admin",
    "knowledge_base_id": "kb-001",
    "business_module": "products"
  }
  ```

### 接口 3：FastAPI 端点（全部 POST）

| 端点 | 请求 | 响应 |
|------|------|------|
| `POST /knowledge/import` | multipart: file + knowledge_base_id(query) | `{"task_id": "...", "message": "导入任务已提交"}` |
| `POST /knowledge/list` | `{"knowledge_base_id": "kb-001", "page": 1, "page_size": 20}` | `{"items": [...], "total": N, "page": 1}` |
| `POST /knowledge/set-status` | `{"ids": [1,2,3], "status": 0}` | `{"success": true, "affected": 3}` |
| `POST /knowledge/delete` | `{"ids": [1,2]}` | `{"success": true, "affected": 2}` |

### 数据库表结构

`knowledges` 表（继承 `BaseModelMixin`）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | int PK autoincrement | 主键 |
| `file_name` | varchar(255) | 原始文件名，not null |
| `line_number` | int | 行号（从 1 开始） |
| `uploader` | varchar(100) | 上传人 userid |
| `upload_time` | bigint | 上传时间戳（毫秒） |
| `last_modified_time` | bigint | 最后修改时间戳（毫秒） |
| `upload_source` | smallint | 上传来源（1=手动上传） |
| `file_type` | varchar(20) | 文件后缀（txt/csv/xlsx） |
| `knowledge_base_id` | varchar(100) | 知识库 ID，indexed |
| `content_md5` | varchar(64) | 内容 MD5，用于去重 |
| `business_module` | varchar(100) | 业务模块名 |
| `status` | smallint | 状态（1=启用, 0=禁用），default=1 |
| `original_text` | text | 原始文本内容 |
| `answer` | text | 答案（问答对模式） |
| `question` | text | 问题（问答对模式） |
| `content_size` | int | 内容字节数 |
| `recall_count` | int | 被召回次数，default=0 |
| `hotness` | int | 热度值，default=0 |
| `is_deleted` | smallint | 逻辑删除标志，从 BaseModelMixin 继承 |
| `created_at` | bigint | 创建时间，从 BaseModelMixin 继承 |
| `updated_at` | bigint | 更新时间，从 BaseModelMixin 继承 |

## Decisions

### D1. 导入流程异步化（API 发布任务 → 消费者执行）

**选择**：`POST /knowledge/import` 端点只做文件类型/大小校验，将文件保存到临时目录后，向 Redis Stream 发布一条 JSON 任务消息，立即返回 `{"task_id": "...", "message": "导入任务已提交"}`。消费者进程消费该消息，执行完整的「读取 → 分段 → 去重 → 向量化 → 存储」流程。

**理由**：
- 文件解析和向量化是 CPU/IO 密集型操作，同步等待会导致 API 超时（尤其大文件）。
- 消费者模式和项目已有的 `utils/consumer.py` 架构完全一致（共用 `aioredis` broker）。
- 返回 `task_id` 后，前端可通过轮询或 WebSocket 查询导入进度（未来可扩展）。

### D2. 策略模式解析文件

**选择**：定义 `KnowledgeStrategy` 抽象基类，`load_and_split(content: bytes, file_name: str) → List[TextChunk]`。三个实现：`TxtStrategy`（按行分块）、`CsvStrategy`（逐行解析，支持问答对）、`ExcelStrategy`（逐行解析 `.xlsx`，支持问答对）。`get_strategy(ext)` 工厂按后缀分发。

**理由**：
- 新增格式只需添加新的 Strategy 子类，无需修改业务逻辑。
- 每种格式的分段策略不同（TXT 按行、CSV/Excel 按行并支持列映射到 question/answer），策略模式最合适。
- 符合开放封闭原则。

### D3. 内容 MD5 去重

**选择**：对每个 chunk 计算 `content_md5 = hashlib.md5(chunk_text.encode()).hexdigest()`，写入前查询 `knowledge_repository.count_by_md5(md5)`，若已存在则跳过并计入 `skipped` 计数。

**理由**：
- 同一文件重复上传时，MD5 相同的内容不会被重复向量化存储，节约存储和算力。
- MD5 计算成本低，去重查询走 PG 索引，效率高。
- 去重结果返回给调用方（`skipped` 计数和具体信息），便于运营人员确认。

### D4. Qdrant 集合启动时自动创建

**选择**：在 `app/core/qdrant.py` 的 `QdrantClient` 初始化后，添加 `ensure_collection()` 方法：检查集合是否存在，若不存在则用 `recreate_collection` 创建（768 维，Cosine 距离，带 payload 索引）。在 `app/main.py` 的启动事件中调用。

**理由**：
- 避免首次部署时手动创建集合的运维操作。
- 生产环境中 Qdrant 集合配置应与代码版本一致，自动创建保证一致性。
- `recreate_collection` 确保每次部署时的配置变更能生效（幂等）。

### D5. 使用 `TextChunk` 统一分段结果

**选择**：定义 `TextChunk` dataclass，包含 `text`（文本内容）、`line_number`（起始行号）、`metadata`（`dict`，可选存储 question/answer 等额外字段）。所有策略的 `load_and_split` 都返回 `List[TextChunk]`。

**理由**：
- 统一消费端（`execute_import`）的分段处理逻辑，无需关心原始文件格式。
- CSV/Excel 策略可设置 `metadata["question"]` 和 `metadata["answer"]`，供消费端填充 Knowledge 模型的 question/answer 字段。
- dataclass 轻量、类型安全、易于序列化。

### D6. 消费者 idempotent + XACK 设计

**选择**：消费者处理完导入流程后调用 `message.ack()`，保证消息不被重复消费。消费过程中临时文件在 `finally` 块中清理。导入失败不会 XREAD 回到 pending 列表（即失败不重试），避免永久阻塞消费组。

**理由**：
- 符合项目已有的消费者模式（XACK + finally 清理）。
- 导入失败通常是文件问题或向量化服务不可用，重试也无意义。
- 临时文件在 finally 块中删除，避免磁盘泄漏。

## Risks / Trade-offs

- **[API 响应无即时结果]** 上传后用户无法立刻看到导入结果 → **缓解**：返回 `task_id`，未来可扩展进度查询接口。
- **[消费者单点]** 消费者进程宕机后 pending 消息不会被处理 → **缓解**：下游消费者恢复后会 rebalance，`XREADGROUP` 自动分配 pending 消息。
- **[Qdrant 不可用]** 消费者向量化阶段 Qdrant 写入失败 → **缓解**：消费者抛出异常，文件不回滚（PG 已写入），需人工介入。
- **[临时文件磁盘泄漏]** 消费者异常退出时 `finally` 未执行 → **缓解**：引入临时文件过期清理机制（如定期扫描 `/tmp/knowledge_import/` 删除超过 1 小时的文件）。
- **[大文件内存占用]** 整个文件内容 `file.read()` 加载到内存 → **缓解**：当前限制文件大小（50MB），大文件场景未覆盖（后续可按需改造为流式读取）。

## Migration Plan

1. 新建 `app/models/knowledge.py` 定义 `Knowledge` 模型，在 `__init__.py` 注册
2. 执行 `alembic revision --autogenerate -m "add knowledges table"` → `alembic upgrade head`
3. 新建 `app/schemas/knowledge.py`（请求/响应契约）
4. 新建 `app/repositories/knowledge.py`（`KnowledgeRepository`）
5. 新建 `app/services/knowledge_strategies/` 策略包（base → txt → csv → excel）
6. 新建 `app/services/knowledge_service.py`（导入 + 查询业务逻辑）
7. 新建 `app/core/qdrant.py`（Qdrant 客户端 + 集合初始化）
8. 在 `app/core/config.py` 新增 `QDRANT_URL`、`QDRANT_API_KEY`、`QDRANT_COLLECTION` 配置
9. 在 `app/main.py` 启动事件中注册 Qdrant 集合初始化
10. 新建 `app/api/endpoints/knowledge.py`（4 个端点），在 `router.py` 注册
11. 在 `utils/constants.py` 定义 `KNOWLEDGE_IMPORT_STREAM`、`KNOWLEDGE_IMPORT_GROUP`、`KNOWLEDGE_CONSUMER_NAME`
12. 在 `utils/consumer.py` 注册 `handle_knowledge_import` 消费者
13. 运行 `ruff format` + `ruff check` + `pytest` 质量检查

**回滚**：移除 `app/models/knowledge.py` 并在 `__init__.py` 取消注册 → `alembic downgrade` 回退迁移 → 删除端点、service、repository、策略包、consumer 注册 → 移除 Qdrant 初始化代码 → 移除配置项。

## 已解决的所有 Open Questions

| 编号 | 问题 | 结论 |
|------|------|------|
| OQ1 | 文件解析采用什么设计模式？ | **策略模式**。定义 `KnowledgeStrategy` 基类，`TxtStrategy`/`CsvStrategy`/`ExcelStrategy` 三个实现，`get_strategy(ext)` 工厂分发 |
| OQ2 | 导入采用同步还是异步？ | **异步导入**。API 只做校验和发布任务，消费者通过 Redis Stream 消费执行，避免阻塞 HTTP |
| OQ3 | 去重策略？ | **内容 MD5 去重**。每段文本计算 MD5，写入前检查 `count_by_md5`，存在则跳过 |
| OQ4 | Qdrant 集合如何管理？ | **启动时自动创建/检查**。`ensure_collection()` 在 FastAPI 启动事件中调用，768 维 Cosine，带 payload 索引 |
| OQ5 | 支持哪些文件格式？ | **TXT、CSV、XLSX**。CSV/Excel 支持逐行解析和问答对模式 |
| OQ6 | 知识条目状态管理？ | **启用/禁用 + 逻辑删除**。`status` 字段控制可见性，`is_deleted` 控制逻辑删除 |
