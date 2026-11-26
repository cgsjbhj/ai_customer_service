## ADDED Requirements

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
