# Implementation Tasks

> 实现顺序遵循依赖方向：基础设施 → 数据层 → 策略模式 → 导入逻辑 → API 端点 → 消费者 → 测试 → 质量检查。
> 每个任务完成后用 `ruff format` + `ruff check` 校验对应后端文件、`pytest` 验证测试。

## 阶段 0：确认 Open Questions

### ✅ 全部 Open Questions 已确认

- [x] **OQ1. 文件解析设计模式** — **策略模式**。基类 `KnowledgeStrategy`，三个实现：`TxtStrategy`/`CsvStrategy`/`ExcelStrategy`
- [x] **OQ2. 异步导入** — API 只做校验和发布任务，消费者通过 Redis Stream 执行导入
- [x] **OQ3. 去重策略** — 内容 MD5 去重，`count_by_md5` 检查
- [x] **OQ4. Qdrant 集合管理** — 启动时自动创建/检查集合
- [x] **OQ5. 支持格式** — TXT、CSV、XLSX
- [x] **OQ6. 状态管理** — 启用/禁用 + 逻辑删除

## 阶段 1：基础设施

- [x] 1.1 在 `app/core/config.py` 新增 Qdrant 配置字段（`QDRANT_URL`、`QDRANT_API_KEY`、`QDRANT_COLLECTION`）
- [x] 1.2 在 `backend/.env.development` 和 `backend/.env.test` 新增 Qdrant 配置模板
- [x] 1.3 实现 `app/core/qdrant.py`（`QdrantClient` 单例 + `ensure_collection()` 自动创建集合）
- [x] 1.4 在 `app/main.py` 启动事件中注册 Qdrant 集合初始化
- [x] 1.5 在 `utils/constants.py` 定义 `KNOWLEDGE_IMPORT_STREAM`、`KNOWLEDGE_IMPORT_GROUP`、`KNOWLEDGE_CONSUMER_NAME`

## 阶段 2：数据层

- [x] 2.1 实现 `app/models/knowledge.py` 定义 `Knowledge` 模型（`knowledges` 表）
- [x] 2.2 在 `app/models/__init__.py` 注册 `Knowledge`
- [x] 2.3 执行 `alembic revision --autogenerate -m "add knowledges table"` 生成迁移脚本
- [x] 2.4 执行 `alembic upgrade head` 建表
- [x] 2.5 实现 `app/schemas/knowledge.py`（请求/响应契约）
- [x] 2.6 实现 `app/repositories/knowledge.py`（`KnowledgeRepository`，含 list/count_by_md5/batch_update_status/soft_delete）

## 阶段 3：策略模式文件解析

- [x] 3.1 实现 `app/services/knowledge_strategies/__init__.py`（`supported_file_types()` + `get_strategy()` 工厂）
- [x] 3.2 实现 `app/services/knowledge_strategies/base.py`（`TextChunk` dataclass + `KnowledgeStrategy` 抽象基类）
- [x] 3.3 实现 `app/services/knowledge_strategies/txt_strategy.py`（按行切割）
- [x] 3.4 实现 `app/services/knowledge_strategies/csv_strategy.py`（逐行解析，支持问答对）
- [x] 3.5 实现 `app/services/knowledge_strategies/excel_strategy.py`（逐行解析 `.xlsx`，支持问答对）

## 阶段 4：导入逻辑

- [x] 4.1 实现 `app/services/knowledge_service.py`：
  - `execute_import()` — 异步执行导入：读取文件 → 分段 → 去重 → 向量化 → 写 PG + Qdrant
  - `list_knowledge()` — 分页查询
  - `update_status()` — 批量更新状态
  - `soft_delete()` — 逻辑删除
  - `_compute_md5()` — 工具函数

## 阶段 5：API 端点

- [x] 5.1 实现 `app/api/endpoints/knowledge.py`：
  - `POST /knowledge/import` — 上传文件，发布异步任务
  - `POST /knowledge/list` — 分页查询知识条目
  - `POST /knowledge/set-status` — 批量启用/禁用
  - `POST /knowledge/delete` — 逻辑删除
- [x] 5.2 在 `app/api/router.py` 注册 `knowledge` 路由

## 阶段 6：消费者

- [x] 6.1 在 `utils/consumer.py` 注册 `handle_knowledge_import` 消费者：
  - 从 `knowledge_import:stream` 消费 JSON 任务
  - 调 `execute_import()` 执行导入
  - `finally` 块清理临时文件 + XACK

## 阶段 7：测试

- [x] 7.1 编写 `tests/unit/test_knowledge_repository.py`（10 个单元测试：CRUD、MD5 去重、批量状态、软删除、分页）
- [x] 7.2 编写 `tests/integration/test_knowledge.py`（7 个集成测试：无认证 401、导入校验、分页查询、状态更新、删除）
- [x] 7.3 编写 `tests/conftest.py` 测试夹具（`knowledge_base_id` 参数化 fixture）

## 阶段 8：质量检查

- [x] 8.1 执行 `ruff format .` 格式化全部新增后端文件
- [x] 8.2 执行 `ruff check .` 确保零警告
- [x] 8.3 执行 `cd backend && .venv/bin/python3 -m pytest` 全部后端测试通过（185 passed）
- [x] 8.4 执行 `cd frontend && npx vitest run` 全部前端测试通过（12 passed）
