## 1. 数据模型与迁移

- [ ] 1.1 新增 `Department` ORM 模型（`name` 唯一、`code` 可选、`sort_order`、`is_active`，继承 Base）。
- [ ] 1.2 新增 `Staff` ORM 模型（`wx_user_id` 唯一、`name`、`department_id` 外键 ON DELETE RESTRICT、`is_active`、`employee_no`/`joined_at`/`remark` 可选，继承 Base）。
- [ ] 1.3 新增 `ChatAnalysisReport` ORM 模型（`report_date` 唯一、状态/指纹/扫描窗口/六类 JSON 字段、`model_name`/`prompt_version`/`retry_count`/`last_error`/`generated_at`，继承 Base）。
- [ ] 1.4 新增 `ChatAnalysisReplyEvent` ORM 模型（事件流水，含 `bucket` 枚举、客户/员工/部门冗余快照、`question_msgid`/`reply_msgid`，继承 Base）。
- [ ] 1.5 在 `app/models/__init__.py` 注册四个新模型。
- [ ] 1.6 编写 Alembic 迁移，建表 + 唯一约束 + 外键 + 所有索引。
- [ ] 1.7 在 dev 库执行迁移或手动建表 + 授权 `app` 用户。

## 2. 员工/部门维护

- [ ] 2.1 `app/schemas/department.py`、`app/schemas/staff.py`：请求/响应 pydantic 契约。
- [ ] 2.2 `app/repositories/department.py`、`app/repositories/staff.py`：CRUD + 列表分页。
- [ ] 2.3 `app/services/department.py`、`app/services/staff.py`：业务编排（重名校验、外键约束、逻辑删除）。
- [ ] 2.4 `app/api/endpoints/department.py`、`app/api/endpoints/staff.py`：POST `/departments/*` 与 `/staff/*`。
- [ ] 2.5 在 `app/api/router.py` 注册两个 router。
- [ ] 2.6 单测：repository（CRUD/分页/逻辑删除）、service（重名、外键）、API 集成测试（认证、参数校验、CRUD 正反向）。

## 3. 配对算法（核心）

- [ ] 3.1 在 `app/services/chat_analysis_report.py` 实现 `ReplyPairingService`：纯函数 `pair(messages) -> List[ReplyEvent]`，不依赖 DB。
- [ ] 3.2 边界覆盖：客户连发仅首条触发、机器人回复算回复、15 分钟超时 `unanswered`、群尾客户消息、空群、单消息群、桶边界 60s/300s/900s/1800s 归入下界桶。
- [ ] 3.3 单测全覆盖上述边界，纯输入输出，零 fixture。

## 4. 报告生成服务

- [ ] 4.1 `app/repositories/chat_analysis_report.py`：报告 CRUD、事件表批量插入/清空、按日期/分桶/员工/部门/客户的聚合查询、`reclaim_stale_generating`。
- [ ] 4.2 `app/services/chat_analysis_report.py:ChatAnalysisReportService.process_date(report_date)`：源数据加载 → 指纹幂等 → 状态机 → 按群配对 → 事件落库 → 按 LLM 分析 → 拼装 JSON 报告。
- [ ] 4.3 单群 LLM 失败隔离：仅对应 JSON 段为空、`last_error` 记录、整体仍可 `succeeded`。
- [ ] 4.4 一览图 KPI / 员工时效分布 / 客户咨询量 TOP N 由 service 从事件表 SQL 聚合计算。
- [ ] 4.5 单测：状态机（pending→generating→succeeded/failed）、幂等跳过、指纹变化重算、retry 上限、单群 LLM 失败不阻塞、空数据日期。

## 5. LLM Agent

- [ ] 5.1 新建 `app/agents/chat_analysis_report/`：`prompts.py`（SYSTEM/TOPIC/UNRESOLVED/COMPLIMENT/CONSOLIDATION）、`schemas.py`（TopicCluster/UnresolvedIssue/ComplimentCriticism）、`PROMPT_VERSION="v1"`。
- [ ] 5.2 按 5.2 决策实现"按群分析后聚合"：每群一次 LLM 调用取三类结构化输出；主题再做一次 CONSOLIDATION 合并全局 TOP。
- [ ] 5.3 证据校验：所有 `evidence_message_ids` 必须在该群消息中存在，无效 ID 移除（同 `group_daily_chat_summary` 范式）。
- [ ] 5.4 单测：mock `get_llm()`，覆盖正常输出、非法 JSON、证据校验失败、跨群聚合。

## 6. 定时任务与手动入口

- [ ] 6.1 `scheduler/chat_analysis/report_task.py:daily_chat_analysis_report()`：09:00 Asia/Shanghai，前一日批处理 + stale 回收。
- [ ] 6.2 在 `scheduler/scheduler.py:register_tasks` 注册 cron 9:00 任务，id=`daily_chat_analysis_report`。
- [ ] 6.3 `scripts/run_chat_analysis_report.py`：CLI `--date`，复用 service。
- [ ] 6.4 单测：cron 注册、补偿回收、幂等、手动入口参数解析。

## 7. 企微应用消息推送（二期，一期不做）

> 一期不做：当前企微 token 权限未到位，需先向企微管理员申请。设计保留在 design.md 4bis 节，凭证已进 `.env.development` 占位，权限到位后按本节直接启用。

- [ ] 7.1 `app/core/config.py` 增 `WEWORK_BOT_AGENT_ID`、`WEWORK_BOT_SECRET`、`WEWORK_BOT_RECEIVERS`（List[str]）字段。
- [ ] 7.2 `.env.development` 占位凭证已就位；`.env.example` 模板已就位。
- [ ] 7.3 `app/utils/wecom_api_client.py`：`httpx.AsyncClient` 封装 `gettoken` / `message.send`，纯 HTTP 层。
- [ ] 7.4 `app/utils/wecom_token_cache.py`：内存缓存 `access_token`（按 corpid+secret 单例，过期前 5 分钟刷新），异步锁防并发刷新。
- [ ] 7.5 `app/services/wecom_notify_service.py:send_report_summary(report)`：拼装 Markdown 内容 + 调 token cache + 调 api client。
- [ ] 7.6 调度任务在报告 `succeeded` 后调用 notify service，失败仅 warning 日志、不影响报告。
- [ ] 7.7 单测：token 缓存命中/过期、api client 网络异常、notify service 拼装内容、调度集成（mock 推送）。

## 8. 报告查询 API

- [ ] 8.1 `app/schemas/chat_analysis_report.py`：各分块响应 schema。
- [ ] 8.2 `app/api/endpoints/chat_analysis_report.py`：POST `/chat-analysis/dates|overview|staff-timeliness|customer-volume|topics|unresolved|compliments|timeout-conversations`。
- [ ] 8.3 在 `app/api/router.py` 注册。
- [ ] 8.4 集成测试：认证、参数校验、未生成 404、不存在 404、各分块正常路径、`timeout-conversations` 分页与 `bucket_filter`。

## 9. 前端展示

- [ ] 9.1 `frontend/src/api/modules/`：`department.ts`、`staff.ts`、`chat-analysis-report.ts`。
- [ ] 9.2 `frontend/src/views/staff/`、`departments/`：CRUD 管理页。
- [ ] 9.3 `frontend/src/views/chat-analysis/`：日报页（顶部日期切换 + 七个分块卡片）。
- [ ] 9.4 `frontend/src/router/index.ts` 注册 `/staff` `/departments` `/chat-analysis` 三条路由（懒加载）。
- [ ] 9.5 `frontend/src/layouts/DefaultLayout.vue` 侧边栏新增三个导航入口。
- [ ] 9.6 前端单测：API 模块请求/响应、关键组件渲染。

## 10. 端到端与归档

- [ ] 10.1 后端全量 `pytest` 通过 + 覆盖率 ≥ 70%。
- [ ] 10.2 前端 `vitest` 全量通过。
- [ ] 10.3 手动跑 `scripts/run_chat_analysis_report.py --date <有数据的日期>`，验证报告 + 推送链路。
- [ ] 10.4 OpenSpec 归档：`/opsx:archive` 移至 `openspec/changes/archive/2026-07-30-chat-analysis-report/`。
