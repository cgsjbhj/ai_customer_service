# 群日聊天运营摘要设计

## 背景

现有 `daily_chat_sync` 在每日 01:00（`Asia/Shanghai`）采集企微会话，并按 `(collect_date, roomid)` 落入 `chat_record_days`。现有页面仅支持按日期浏览群列表和逐条原始消息。用户已确认首版要产出客服运营摘要：概览、客户诉求/问题、客服处理、待跟进事项、风险和原文证据，并在每日 03:00 以独立定时任务生成。

约束：

- 后端按 `endpoints → services → repositories → models` 分层；端点只做参数校验与服务调用。
- 新模型继承项目逻辑删除基类，查询经 `ActiveQuery` 过滤逻辑删除。
- 新业务 API 使用 POST，统一返回 `{code, msg, data}`，并由全局认证保护。
- 调度、LLM 调用和数据库访问均必须为异步；不得在事件循环执行同步阻塞 I/O。
- 后端与前端实现严格隔离，分别完成全量测试后再做端到端验证。

## 目标与非目标

### 目标

1. 为每个已完成采集的“群 + 日期”生成一条可重算的结构化运营摘要。
2. 03:00 任务具备幂等、补偿和有限重试能力，且不因单个群失败阻塞其他群。
3. 前端支持按日期分页查看摘要、查看详情，并跳转至同一群日的原始记录。
4. 所有事实类结论均能关联到源消息 ID，页面展示的证据只能来自数据库中的原文。

### 非目标

- 不修改企微采集范围；图片仍以既有 `【图片】` 占位符参与上下文，不做 OCR 或下载。
- 不生成跨群、跨天或跨周期汇总，不自动创建工单、发送通知或分配负责人。
- 不暴露人工“立即重生成”接口；异常由定时补偿和运维日志处理。
- 不改变现有 `/chat-records/*` 查询行为或消息 JSON 结构。

## 方案对比

### 方案 A：采集任务内联生成摘要

采集完成后直接调用 LLM。

- 优点：流程直观，摘要延迟最低。
- 缺点：LLM 超时或限流会延长、甚至影响会话采集；采集与 AI 编排职责耦合；不符合“新增独立定时任务”的要求。

### 方案 B：独立 Asyncz 定时任务 + 数据库存储（选择）

每日 03:00 扫描已采集且需要处理的群日记录，以服务层调用现有异步 LLM，并持久化结构化结果。

- 优点：与采集解耦，复用现有 RedisStore、Asyncz 和 LLM 配置；失败可独立补偿；无需引入新基础设施。
- 缺点：存在最多两小时的计划延迟；需要显式处理源数据刷新和重试。

### 方案 C：通过消息队列投递每个群日摘要作业

采集后发布消息，消费者并发生成。

- 优点：更低延迟和更高吞吐。
- 缺点：需要消息幂等、死信、可观测性与部署扩容设计；当前日任务量尚未证明需要该复杂度。

选择方案 B。若连续出现单日大量群聊导致 03:00 窗口无法完成，再以同一摘要表为幂等边界演进至方案 C。

## 架构设计

```text
Asyncz scheduler (03:00 Asia/Shanghai)
  └─ daily_chat_summary
       └─ ChatSummaryBatchService
            ├─ ChatRecordRepository: 读取已采集群日记录
            ├─ ChatSummaryRepository: 查找/锁定/保存摘要状态
            ├─ ChatSummaryService
            │    ├─ 规范化消息、计算 source_fingerprint
            │    ├─ token 预算分段摘要 → 汇总摘要
            │    ├─ get_llm().ainvoke(...)
            │    └─ Pydantic 校验 + 证据 ID 回填原文
            └─ PostgreSQL: chat_record_days / group_daily_chat_summaries

Vue 群日摘要页
  └─ Axios API module → POST summary endpoints → service → repository
       └─ 点击“查看原记录”携带 collect_date + roomid 跳转群聊记录页
```

### 模块职责

- `app/models/group_daily_chat_summary.py`：持久化模型，仅定义字段和约束。
- `app/repositories/group_daily_chat_summary.py`：摘要 CRUD、待处理查询、状态更新；不含提示词或 LLM 调用。
- `app/services/group_daily_chat_summary.py`：幂等判断、转录构造、分段、LLM 编排、结构校验和状态流转。
- `app/agents/group_daily_chat_summary/prompts.py`：版本化的系统/输出约束提示词；复用 `app/agents/llm.py:get_llm()`。
- `scheduler/chat_summary/summary_task.py`：03:00 批处理入口，只编排 session、批次和日志。
- `app/api/endpoints/group_daily_chat_summary.py`：请求解析、认证 DI、调用服务及统一响应。
- `frontend/src/api/modules/group-daily-chat-summary.ts`：唯一 HTTP 入口；视图不得直接使用 Axios。
- `frontend/src/views/chat-summaries/GroupDailyChatSummaryView.vue`：日期筛选、表格、详情和原记录下钻。

## 数据模型

新增表 `group_daily_chat_summaries`，唯一键 `(collect_date, roomid)`；二者与 `chat_record_days` 一一对应，但不创建数据库外键，避免历史清理或采集重放时的级联副作用。

| 字段 | 类型 | 说明 |
|---|---|---|
| `collect_date` | Date | 会话归属日（上海时区） |
| `roomid` | String(255) | 企微群 ID |
| `room_name` | String(255), nullable | 生成时快照，供摘要列表直接展示 |
| `source_message_count` | Integer | 参与生成的消息数量 |
| `source_fingerprint` | String(64) | 由稳定排序后的 `msgid/from_user/content/msgtime/msgtype` 计算的 SHA-256 |
| `summary_json` | JSON | 经 schema 校验的结构化摘要 |
| `status` | String(16) | `pending` / `generating` / `succeeded` / `failed` / `stale` |
| `retry_count` | Integer | 当前指纹下已失败次数 |
| `last_error` | Text, nullable | 截断后的非敏感失败原因 |
| `model_name` | String(255), nullable | 本次生成实际模型标识 |
| `prompt_version` | String(32) | 便于后续提示词升级重算 |
| `generated_at` | DateTime(timezone) | 成功生成时间 |
| 基类字段 | inherited | `id`、审计字段、`is_deleted` 等逻辑删除字段 |

`summary_json` 固定结构：

```json
{
  "overview": "不超过 300 字的会话概览",
  "customer_issues": [{"title": "", "detail": "", "priority": "low|medium|high", "evidence_message_ids": ["..."]}],
  "service_actions": [{"action": "", "outcome": "", "evidence_message_ids": ["..."]}],
  "follow_ups": [{"item": "", "priority": "low|medium|high", "evidence_message_ids": ["..."]}],
  "risks": [{"description": "", "level": "low|medium|high", "evidence_message_ids": ["..."]}]
}
```

所有数组允许为空。字段中不得推断未在会话中出现的负责人、截止时间或事实；缺少可验证证据的结论不写入结构化项。

## 摘要生成与数据一致性

1. 03:00 任务只选择 `CollectionTracker` 标记为采集完成的日期记录；优先处理昨日，随后补偿最近 7 天内 `pending`、`stale` 或尚未超过 3 次的 `failed` 记录。
2. 每条记录生成前计算 `source_fingerprint`。不存在摘要、摘要指纹不同、状态为 `pending/stale`，或可重试失败时才领取任务；同指纹的 `succeeded` 记录跳过。
3. repository 以条件更新将可处理记录原子地变为 `generating`，防止补跑或多实例重复调用 LLM。
4. 消息按 `msgtime` 升序规范化，保留发送人显示名、发送人类型、类型、内容和 `msgid`。超过模型上下文预算时，先对连续片段生成中间摘要，再将中间摘要合并为最终 JSON；小会话只需一次调用。
5. LLM 返回先经 Pydantic schema 严格校验。服务再校验每一个 `evidence_message_ids` 均来自本次源消息，并由这些 ID 回查、重建页面展示的证据原文；模型生成的引用文本不可信也不落库。
6. 成功后在同一事务写入摘要、指纹、模型和生成时间并置 `succeeded`。可预期异常置 `failed`、记录安全错误信息和递增重试数；单项异常记录日志后继续下一项。
7. 任务启动时将长期滞留的 `generating` 记录（超过配置超时）置为 `stale`，让其由正常补偿路径重新领取。

## 接口契约

所有接口经全局 `get_current_user` 认证，使用 POST 并返回 `{code, msg, data}`；业务服务抛 `AppException`，端点不得直接抛 `HTTPException`。

### `POST /chat-summaries/dates`

请求体：`{}`。

成功 `data`：`["2026-07-26", "2026-07-25"]`，只返回至少有成功摘要的日期，倒序排列。

### `POST /chat-summaries/list`

请求体：

```json
{"collect_date":"2026-07-26","page":1,"page_size":20}
```

`collect_date` 为空时默认为上海时区昨天；`page_size` 仅允许项目已有分页枚举。

成功 `data`：

```json
{
  "items": [{"collect_date":"2026-07-26","roomid":"wr...","room_name":"客户群","source_message_count":32,"overview":"...","status":"succeeded","generated_at":"2026-07-27T03:04:00+08:00"}],
  "page":1,
  "page_size":20,
  "total":1
}
```

### `POST /chat-summaries/detail`

请求体：`{"collect_date":"2026-07-26","roomid":"wr..."}`。

成功 `data` 返回上述摘要键以及完整 `summary_json`；每条证据附带由真实源消息回查得到的 `msgid`、发送人、格式化时间和内容。记录不存在或未生成成功时返回业务“资源不存在/尚未生成”错误，不伪造空摘要。

## 前端交互

- 在“会话挖掘”导航下新增“群聊摘要”，与既有“群聊记录”并列；路由懒加载且受现有登录守卫保护。
- 默认选中昨天，日期组件只允许接口返回的可用日期；按日期加载分页摘要表。
- 表格展示群名称、日期、消息数、概览、风险级别（取最高级）和生成时间。点击“查看摘要”在详情抽屉/弹窗展示五个结构化区块及证据。
- 详情中的“查看原记录”跳转既有群聊记录视图，保留 `collect_date` 和 `roomid` 路由 query；原页面据此自动定位群和打开消息详情。
- 加载、空状态和接口异常沿用 Naive UI 及项目 `useMessage` 约定；不硬编码后端地址。

## 安全与可观测性

- 聊天记录与摘要均属于敏感客户内容：日志只记录日期、群 ID、消息数、耗时、状态及错误分类，禁止记录原文、提示词或 LLM 返回正文。
- 不将 LLM API Key、企微凭证或完整模型请求写入数据库；配置仍从环境变量读取。
- 记录批次级开始/结束、扫描数、成功/失败/跳过数、每群耗时与调用异常，以便告警和问题定位。

## 迁移与回滚

- Alembic 新增摘要表及唯一索引，不修改 `chat_record_days`。
- 上线后，03:00 任务先补偿最近 7 天已采集记录；更早历史数据不自动回填。
- 回滚仅停用任务、路由和前端入口；摘要表保留且不影响现有采集与查询。恢复后以 `source_fingerprint` 幂等续跑。

## 测试策略

- repository：待处理筛选、唯一键 upsert、状态条件领取、逻辑删除过滤。
- service：空/短/超长转录、同指纹跳过、指纹变更重算、LLM JSON 校验、无效证据剔除、失败重试上限。
- scheduler：03:00 cron 注册、任务只处理采集完成记录、单群失败不影响后续群。
- API：认证、分页与参数错误、列表/详情成功、尚未生成和不存在错误。
- frontend：API 模块请求契约；Playwright 覆盖日期筛选、摘要详情、证据展示及原记录下钻。
- 实现后必须执行 `cd backend && .venv/bin/python -m pytest` 与 `cd frontend && npx vitest run`；涉及页面流程再执行 Playwright E2E，并输出测试报告后再归档。
