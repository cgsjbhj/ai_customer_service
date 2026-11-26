## Why

知识库目前唯一的入库途径是文件导入（txt/csv/xlsx 异步任务），缺少单条手工新增 QA 的能力——运营想补充一条问答只能编辑文件重新导入。同时，`Knowledge` 模型已有 `question`/`answer` 字段且检索 keyword 路已覆盖它们，但管理端编辑表单只提供「原始文本」单框，QA 型知识的问答结构与编辑体验割裂。

## What Changes

- 新增 `POST /knowledge/create` 端点：手工单条新增 QA（question + answer），同步完成向量化写入（PG + Qdrant），无需源文件
- 新增内容查重：`content_md5` 命中既有条目时直接报错；并发同内容请求以 Redis md5 短锁防护
- 扩展 `POST /knowledge/update` 契约：新增 `question`/`answer` 可选编辑入口（与 `original_text` 互斥）；编辑后内容与其他知识重复时报错（排除自身）
- 前端知识库管理页：新增「新增 QA」对话框（问题/回答双框）；编辑对话框按知识形态智能切换——QA 型（question 非空）显示问题/回答双框，纯文本型（如操作指引导入）保留原始文本单框

## Capabilities

### New Capabilities

（无——全部落在既有知识库能力域内）

### Modified Capabilities

- `knowledge-base`: 新增两条 requirement——「手工新增 QA 条目」（create 端点行为：非空校验、拼接约定、md5 查重、Redis 短锁、Qdrant 同步双写、溯源字段占位）与「单条编辑知识（QA/纯文本双形态）」（update 端点 question/answer 编辑入口、互斥校验、重拼与重向量化、编辑查重排除自身）

## Impact

- **后端**（`backend/app/`）：
  - `schemas/knowledge.py`：新增 `KnowledgeCreateRequest`；`KnowledgeUpdateRequest` 增加 `question`/`answer`
  - `services/knowledge_service.py`：新增 `create_knowledge_qa`；`update_knowledge` 扩展 QA 编辑分支；新增共用查重辅助
  - `api/endpoints/knowledge.py`：新增 `POST /knowledge/create` 路由
- **前端**（`frontend/src/`）：
  - `api/modules/knowledge.ts`：新增 `KnowledgeCreate`/`createKnowledge`；`KnowledgeUpdate` 扩展字段
  - `views/knowledge/KnowledgeView.vue`：新增对话框 + 编辑表单智能切换
- **测试**：后端 pytest（service 单测 + API 集成）；前端 vitest（API 模块 + 表单行为）
- **不受影响**：检索链路（`retrieval_service`）、导入链路（策略/消费者）、删除链路均零改动——QA 条目沿用既有向量与检索约定
