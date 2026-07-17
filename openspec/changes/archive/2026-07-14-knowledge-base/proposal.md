## Why

当前系统作为 AI 客服后端，知识库是 RAG（检索增强生成）的核心数据源。系统需要将运营人员上传的知识文件（TXT / CSV / Excel）经过「分段 → 去重 → 向量化 → 存储」流程导入向量数据库（Qdrant）和关系数据库（PostgreSQL），支撑后续的语义检索和问答能力。

**关键诉求**：
- 文件解析和向量化是 CPU/IO 密集型操作，直接同步阻塞在 HTTP 请求中会导致 API 超时和雪崩，必须异步化。
- 支持多种文件格式（TXT、CSV、Excel），且未来可扩展新格式。
- 导入过程需要去重（基于内容 MD5），避免同一段知识被反复存储。
- Qdrant 向量存储目前无集合自动创建机制，首次启动必须显式初始化。

## What Changes

### 后端 — 知识库模型与数据库

- 新建 SQLAlchemy ORM 模型 `Knowledge`（`knowledges` 表），含：文件名、行号、上传者、上传时间、知识库 ID、内容 MD5、原始文本、回答、问题、内容大小、状态、召回次数、热度等字段。
- 继承 `BaseModelMixin` 获得逻辑删除（`is_deleted`）和时间戳（`created_at`、`updated_at`）字段。
- 在 `app/models/__init__.py` 注册模型。
- 生成 Alembic 迁移脚本并执行建表。

### 后端 — 策略模式文件解析

- 定义抽象基类 `KnowledgeStrategy`，接口：`load_and_split(content: bytes, file_name: str) → list[TextChunk]`。
- 实现三个策略：
  - `TxtStrategy`：按行切割，每行为一个 chunk，逐行 yield。
  - `CsvStrategy`：解析 CSV，可选将整行作为文本或逐列组合为问答对（question / answer）。
  - `ExcelStrategy`：解析 `.xlsx`，每行一个 chunk，可选问答对模式。
- `supported_file_types()` 返回支持的后缀集合（`txt`、`csv`、`xlsx`）。
- `get_strategy(ext)` 工厂函数返回对应策略实例。

### 后端 — 知识库 API 端点

遵循项目端点"必须 POST"规则，新增三个端点：

- `POST /knowledge/import`：接收上传文件 + 知识库 ID，校验文件类型/大小，保存临时文件，发布异步任务到 Redis Stream，立即返回任务 ID。
- `POST /knowledge/list`：分页查询知识库条目，支持按知识库 ID 和状态筛选。
- `POST /knowledge/set-status`：批量启用/禁用知识条目。
- `POST /knowledge/delete`：逻辑删除知识条目。

### 后端 — 异步消费者

- 新增 Redis Stream `knowledge_import:stream`，消费者组 `knowledge_import:group`。
- 消费者从 Stream 消费任务，调 `execute_import()` 执行完整导入流程（读取文件 → 分段 → 去重 → 向量化 → 写 PG + Qdrant），完成后删除临时文件并 XACK。

### 后端 — Qdrant 集合初始化

- 启动时检查 Qdrant 集合是否存在，若不存在则创建（768 维，Cosine 距离，支持 `knowledge_id`、`knowledge_base_id`、`file_name`、`business_module`、`status`、`uploader` 等 payload 索引）。

### 后端 — Repository 层

- 新增 `KnowledgeRepository`：封装 `add`、`get_by_id`、`list_by_knowledge_base`、`count_by_md5`、`batch_update_status`、`soft_delete` 等方法。

## Capabilities

### New Capabilities

- `knowledge-base-import`：知识文件导入能力
  - 多格式支持（TXT / CSV / Excel）
  - 策略模式文件解析，可扩展
  - 异步导入，不阻塞 API
  - 内容 MD5 自动去重
  - 向量化存储至 Qdrant
- `knowledge-base-query`：知识库查询与管理能力
  - 分页查询
  - 批量启用/禁用
  - 逻辑删除
  - 全 POST 接口

## Impact

### 后端

- **新增**：`app/models/knowledge.py`（ORM 模型）
- **新增**：`app/schemas/knowledge.py`（请求/响应契约）
- **新增**：`app/repositories/knowledge.py`（数据访问层）
- **新增**：`app/services/knowledge_service.py`（导入 + 查询业务逻辑）
- **新增**：`app/api/endpoints/knowledge.py`（4 个 POST 端点）
- **新增**：`app/services/knowledge_strategies/`（策略模式包，含 base / csv / excel / txt 策略）
- **新增**：`app/core/qdrant.py`（Qdrant 客户端单例 + 集合初始化）
- **新增**：`utils/constants.py`（常量定义：Redis Stream/Group 名称等）
- **修改**：`app/models/__init__.py`（注册新模型）
- **修改**：`app/api/router.py`（注册知识库路由）
- **修改**：`app/core/config.py`（新增 Qdrant 配置字段）
- **修改**：`app/main.py`（启动时初始化 Qdrant 集合）
- **修改**：`utils/consumer.py`（注册知识库导入消费者）
- **新增**：Alembic 迁移脚本
