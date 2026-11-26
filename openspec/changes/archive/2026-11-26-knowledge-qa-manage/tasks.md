## 1. 后端契约层

- [x] 1.1 `app/schemas/knowledge.py` 新增 `KnowledgeCreateRequest`（question/answer/knowledge_base_id 必填非空、business_module 默认空串，strip 校验；长度上限 question ≤ 500 / answer ≤ 5000，D10）
- [x] 1.2 `KnowledgeUpdateRequest` 增加 `question`/`answer` 可选字段（与 `original_text` 互斥校验；长度上限与新增一致）

## 2. 后端 service 层与基础设施

- [x] 2.1 `app/services/knowledge_service.py` 新增查重辅助：`lock:qa_md5:{md5}` 短锁 + 锁内 EXISTS 语义查重（`count_by_md5` 改造为存在性查询，支持 `exclude_id`，供新增/编辑共用）
- [x] 2.2 新增 `create_knowledge_qa(db, req, uploader)`：非空/长度校验 → 拼接 `original_text` → md5 → 锁内查重（重复/抢锁失败抛 `INVALID_REQUEST`）→ 构造 Knowledge 行（占位溯源值 D5）→ 同步 embed → flush → Qdrant upsert（6 字段 payload）→ commit → 释放锁；**临界区覆盖「查重 → COMMIT 完成」全程（D3/C2，严禁中途释放）**
- [x] 2.3 扩展 `update_knowledge`：QA 双形态分支（question/answer 同传且非空 → 重拼/重算/重向量化）、互斥校验业务错误、文本变更路径进锁查重（排除自身，临界区同样覆盖到 commit）、仅元数据变更不查重不重向量化
- [x] 2.4 `app/services/embedding_service.py`：`AsyncOpenAI` 单例构造显式设置 `timeout=30`、`max_retries=2`（D8/C1；核对锁 TTL ≥ 90s 最坏耗时）
- [x] 2.5 新增 alembic 迁移：`knowledges.content_md5` BTREE 索引（`CREATE INDEX CONCURRENTLY`，D9/Q1）；模型 `content_md5` 列补 `index=True`

## 3. 后端 endpoint 层

- [x] 3.1 `app/api/endpoints/knowledge.py` 新增 `POST /knowledge/create` 路由（`get_current_user` 鉴权，返回 `ApiResponse[KnowledgeItem]`）

## 4. 后端测试

- [x] 4.1 service 单测：`tests/unit/test_knowledge_service.py` 补 create 成功（PG 字段断言 + embed/upsert 调用断言）、空 question/answer、内容重复、锁冲突、超长业务错误（500/5000 边界值）
- [x] 4.2 service 单测：update QA 分支（重拼/md5 重算/重向量化）、互斥业务错误、编辑撞重复（排除自身）、仅元数据变更不触发 embed、QA 编辑超长业务错误
- [x] 4.3 API 集成测试：`tests/integration/test_knowledge.py` 补 `POST /knowledge/create`（成功/重复/未认证 401/超长）
- [x] 4.4 并发专项测试：模拟同内容并发双请求，断言锁串行化后第二条命中重复报错（验证临界区覆盖 commit，C2）
- [x] 4.5 执行 `cd backend && .venv/bin/python3 -m pytest` 全量通过

## 5. 前端 API 层

- [x] 5.1 `src/api/modules/knowledge.ts` 新增 `KnowledgeCreate` 接口与 `createKnowledge()`；`KnowledgeUpdate` 扩展 `question`/`answer` 可选字段

## 6. 前端页面

- [x] 6.1 `KnowledgeView.vue` 工具栏新增「新增 QA」按钮 + NModal 双框表单（question/answer textarea 启用 `show-count` + `maxlength`（500/5000，实时显示当前字数/上限，D10）、knowledge_base_id、business_module），成功后 `load(true)` 刷新
- [x] 6.2 编辑对话框智能切换：`row.question` 非空 → question/answer 双框（同样启用 `show-count` + `maxlength`）；为空 → original_text 单框（现状）；提交载荷按形态只传对应字段

## 7. 前端测试

- [x] 7.1 vitest：`createKnowledge` API 函数与提交载荷；编辑表单双形态切换与互斥载荷；字数计数与超长截断（maxlength 行为）
- [x] 7.2 执行 `cd frontend && npx vitest run` 全量通过

## 8. 收尾验证

- [x] 8.1 后端 `ruff format . && ruff check .` 无错误警告；前端 `prettier --write . && eslint .` 通过
- [x] 8.2 手工 E2E 自验证：启动前后端，走通「新增 QA（含字数显示）→ 列表可见 → 编辑（双框/单框两形态）→ 重复内容被拦截 → 超长被拦截」
- [ ] 8.3 部署前置检查：线上库对查重 SQL 跑一次 `EXPLAIN (ANALYZE, BUFFERS)` 确认走索引（D9）；确认 alembic 迁移在生产正常执行
