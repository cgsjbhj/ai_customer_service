## Context

知识库写入链路现状（约束设计的既成事实）：

- 唯一入库途径是文件导入异步任务：COS 下载 → 策略分段 → md5 去重（skip 语义）→ 批量 embed → PG + Qdrant 双写
- `Knowledge` 模型已有 `question`/`answer` 字段；`TxtStrategy` FAQ 模式的产物约定为 `original_text = f"{question}\n{answer}"`（`txt_strategy.py:185-189`）
- 向量锚点、去重锚点均为 `original_text`；Qdrant point id = PG 主键，payload 固定 6 字段
- `update_knowledge` 已有「改 `original_text` → 重算 md5 → 同步重 embed → Qdrant upsert」的同构路径，但**不做查重**
- 检索 keyword 路对 `question`/`original_text` 做 ILIKE；dense 路按 status=1 过滤
- 前端 `KnowledgeView.vue` 已有成熟的 NModal 表单模式（导入/编辑对话框）

## Goals / Non-Goals

**Goals:**

- 手工单条新增 QA：同步双写 PG + Qdrant，重复内容显式报错，并发安全
- 编辑表单 QA 化：QA 型知识按 question/answer 双框编辑，纯文本型保持单框，编辑同样查重
- 新增/编辑复用同一套拼接、指纹、向量化约定，不引入第二套数据形态

**Non-Goals:**

- 不做批量新增（用户已拍板单条）
- 不做纯文本知识 → QA 的形态转换（编辑表单按形态智能切换，转换需删除后手工重建）
- 不改动导入/检索/删除链路
- 不迁移存量数据：既有纯文本知识保持原状
- 请求体（HTTP body）层面的通用大小限制不在本 change 范围（审核 M2，另行单独分析——pydantic 校验发生在 JSON 解码之后，根治需应用层/反代层方案）
- 不引入 `content_md5` 唯一约束（审核 C3 备选方案，涉及存量重复清理与导入语义变化，留待单独评估）

## Decisions

### D1: 同步写入，不走异步任务

单条新增只调用一次 embedding，同步耗时可接受；`update_knowledge` 已确立「同步 embed + upsert」先例。
**备选**：复用 Redis Stream 异步任务（文件导入模式）——单条场景引入任务状态轮询，复杂度不成比例，弃。

### D2: `original_text = f"{question}\n{answer}"` 拼接约定

与 `TxtStrategy` FAQ 产物完全同构：向量锚点、`content_md5`、keyword 检索、列表展示均无需任何特判。
**备选**：`original_text` 只存 question、answer 独立——keyword 路将搜不到答案内容，且与导入产物形态割裂，弃。

### D3: 查重语义与 Redis 短锁

- 新增与编辑共用查重辅助：锁 `lock:qa_md5:{md5}`（SET NX EX），锁内以 EXISTS 语义查重（`count_by_md5` 改造为存在性查询，编辑时排除自身 id）
- **临界区边界（审核 C2 钉死）**：锁 MUST 覆盖「查重 → PG COMMIT 完成」全程。PG READ COMMITTED 下未提交行对并发查重不可见，锁若在 flush 后提前释放则防双插失效；实现时严禁把 embed/Qdrant 挪出临界区「优化」
- **锁 TTL 与 embed 最坏耗时匹配（审核 C1）**：TTL 不再照抄文件锁的 180s 假设，MUST 满足 `TTL ≥ embed 超时 × (1 + 重试次数)`；配合 D8 的显式超时（30s × 3 = 90s < 180s）后 180s 成立
- 锁 key 前缀与文件锁区隔：文件锁保护「COS 上传 + file_record 双插」临界区，QA 锁保护「文本重复插入」，生命周期不同不共用
- md5 命中 → `INVALID_REQUEST` + 「内容重复」message（知识库域错误一贯复用 1001，不为重复单开新码）；抢锁失败 → `INVALID_REQUEST` + 「处理中，请稍后重试」
- 编辑查重仅覆盖文本变更路径；仅改 `status`/`business_module`/`hotness` 不进锁不查重

### D4: update 契约双形态互斥，不留兼容

`KnowledgeUpdateRequest` 保留 `original_text` 并新增 `question`/`answer`（三者皆可选）；`question`/`answer` 与 `original_text` 同传 → 业务错误（`AppException` code=1001，HTTP 状态沿用全局异常处理器默认，见 spec 错误表达约定）。前端同 change 内同步改造，不写新旧契约兼容代码。

### D5: 手工新增的溯源占位值

`file_name="手工录入"`、`file_type="qa"`、`upload_source=2`、`file_record_id=NULL`、`line_number=0`。
- `file_record_id=NULL` 有既有先例（模型注释认可历史数据为 NULL），删除链路已正确跳过 ref 联动
- `upload_source=2` 让「手工录入 vs 文件导入」未来可按数值筛选，无需字符串推断

### D6: 前端编辑表单智能切换

打开编辑对话框时按 `row.question` 非空判定：双框（question/answer）或单框（original_text）。提交载荷按形态只传对应字段，天然满足 D4 互斥。
新增对话框固定双框 + `knowledge_base_id` + `business_module`，复用导入对话框的字段交互模式。

### D7: 双写顺序沿用既有模式

flush（拿 PG id）→ Qdrant upsert → commit。与 `execute_import`/`update_knowledge` 现状一致，不引入新顺序。

### D8: Embedding 客户端显式超时（审核 C1 修复）

`embedding_service.py` 的模块级 `AsyncOpenAI` 单例当前未设超时——SDK 默认 600s × 2 次重试（最坏 ≈30 分钟），任何含 embed 的锁临界区都会在租约过期后失守。
本 change 构造客户端时显式设置 `timeout=30`（秒）、`max_retries=2`，使 embed 最坏耗时 90s 有上界，支撑 D3 的锁 TTL 等式。
**影响面**：该单例被检索（query embed）、导入（批量 embed）、update 复用，超时收紧对它们同样是行为变化——检索 query 单次 embed 正常耗时远低于 30s，收紧只裁掉卡死场景，属正向修复。

### D9: content_md5 加 BTREE 索引 + 查重 EXISTS 化（审核 Q1 修复）

现状 `knowledges.content_md5` 无索引（模型与建表迁移 956a2fac63b6 均未加），每次查重全表扫描；导入链路每条 chunk 查一次已是 O(N×M)，本 change 让 API 新增与每次编辑也查，必须补索引：

- 新增 alembic 迁移为 `content_md5` 建 BTREE 索引（`CREATE INDEX CONCURRENTLY` 避免锁表）
- 查重查询改 EXISTS/`LIMIT 1` 语义（只需存在性，不需要计数）
- 线上实际执行计划在部署前用 `EXPLAIN (ANALYZE, BUFFERS)` 验证一次（本地验证受限，见验证任务）

**备选**：`content_md5` 唯一约束可根治所有路径的双插（含文件导入，见审核 C3），但需先清理存量重复行且改变导入 skip 语义为冲突处理——影响面大，本 change 不做，留待单独评估。

### D10: 问答文本长度上限（审核 M1）

- 后端：`question ≤ 500` 字符、`answer ≤ 5000` 字符（pydantic `max_length`），超限返回业务错误（code=1001「超长」提示）。上限量级参照 `TxtStrategy.max_answer_chars=1500` 的切分先例放宽制定，可在实现评审时调整
- 前端：question/answer 的 textarea 组件启用 `show-count`（显示当前字数/上限）+ `maxlength`（原生截断），新增与编辑（QA 双框）两处一致
- 纯文本形态的 `original_text` 编辑不加新上限（现状行为保持）

## Risks / Trade-offs

- [Qdrant upsert 成功但 PG commit 失败 → 孤儿 point] → 与现状一致；检索回查 PG 为 None 时既有逻辑已过滤悬空 point，危害限于无效向量占位。不在本 change 放大处理
- [同 id 并发编辑 → PG/Qdrant 版本错位（审核 C4）] → 现状 `update original_text` 已存在的 last-write-wins 竞态，本 change 不恶化；危害限于向量与文本版本错配影响召回相关性，上下文组装仍以 PG 文本为准。按 id 加编辑锁或乐观版本号留待后续
- [文件导入与手工新增跨链路并发 → 双插窗口（审核 C3）] → 单 change 内不纳入导入链路改造；文件导入去重频率低且重插对检索影响有限，记为已知边界，唯一约束方案单独评估
- [纯文本知识无法转 QA] → 智能切换的固有取舍，spec 已明示；需要转换时删除后手工重建
- [编辑查重对「与他人内容相同」的合法场景（如刻意双份）一律拒绝] → 与用户拍板的严格语义一致；如后续需要放开，只改查重分支一处

## Migration Plan

纯增量变更，无存量数据迁移。部署顺序无特殊要求（前后端同仓库同 change，随版本一起发布）。回滚 = 还原代码，新增的 QA 条目作为普通知识数据留存，不阻碍回滚。
