# 聊天记录分析报告

## 背景与目标

群聊记录已稳定按 `(collect_date, roomid)` 落库（`chat_record_days`），但运营目前只能逐群浏览原始消息。运营管理层需要一个**日报级**视角：对前一日 09:00–18:30 工作时段的群聊做时效、客户、主题、表扬批评、未解决问题等多维度分析，回答「谁回复快、谁被表扬、客户最关心什么、什么问题转需求」等管理问题。

与既有 `group_daily_chat_summary`（按群粒度的运营摘要）的区别：

- 维度不同：本报告是**跨群全局日报**，摘要能力是**单群日运营摘要**。
- 算法不同：本报告以「客户问 → 员工答」配对算法为核心产出时效指标，摘要依赖 LLM 提炼。
- 受众不同：本报告面向**管理层**，摘要面向**一线运营**。
- 复用关系：本报告的 LLM 主题/表扬/未解决分析，**复用** `get_llm()` 客户端与按群分析的工程范式，但不复用其提示词和摘要表。

## 变更内容

### 新增能力

- `staff-department`：在页面上维护员工主数据（含部门归属、在职状态），用于时效与表扬/批评维度的人物切面。
- `chat-analysis-report`：每日 09:00（Asia/Shanghai）对前一日群聊数据生成跨群日报；产出七项分析维度并持久化结构化结果。
- `chat-analysis-report-display`：在系统页面上展示日报数据，支持按日期切换与下钻到原始会话。

### 变更能力

- 无（不修改采集、摘要、对话、知识库等既有能力）。

## 核心算法

### 客户问 → 员工答 配对（算法 A）

按 `msgtime` 升序扫描单个群的消息流：

1. 遇到一条 `sender_type=3`（客户）的消息，记为「待回答回合」，起始时间为该消息 `msgtime`。
2. 后续第一条 `sender_type ∈ {1,2}`（机器人或员工）的消息即视为该回合的回复：
   - 回复时长 = 回复消息 `msgtime` − 客户消息 `msgtime`
   - 回复人 = 该回复消息的发送者（机器人 `sender_type=1` 也算回复，便于评估机器人兜底覆盖率）
   - 结束当前回合，进入下一次扫描。
3. 客户消息触发后 15 分钟内未出现员工/机器人回复 → 标记为 `unanswered`（未回复），独立成桶。
4. 客户在等待期间连续发言：仅以**首条**客户消息作为回合起点，后续客户消息不触发新回合（避免重复计时）。
5. 时长分桶（已回复）：`under_1` (<60s)、`1_5` (60–300s)、`5_15` (300–900s)、`15_30` (900–1800s)、`over_30` (>1800s)。
6. 不做时间段区分：扫描前一日的全部消息，统一算法处理。

### 配对事件落库

每个「待回答回合」产出一条 `chat_analysis_reply_events` 记录，含客户身份、回复人（可空）、时长、分桶、是否未回复、所在群、原文 `msgid` 等。模块 2/3/8 与一览图 KPI 全部由该事件表 SQL 聚合得到。

## 影响范围

### 后端

- **新增 ORM 模型**：`Department`、`Staff`、`ChatAnalysisReport`、`ChatAnalysisReplyEvent`。
- **新增 Alembic 迁移**：建表 + 索引 + 外键 + 唯一约束。
- **新增分层组件**：
  - `app/repositories/`：`department.py`、`staff.py`、`chat_analysis_report.py`（事件表 CRUD + 多维聚合查询）。
  - `app/services/`：`department.py`、`staff.py`（员工/部门维护业务）；`chat_analysis_report.py`（配对算法、报告编排、LLM 调用拼装）；`wecom_notify_service.py`（企微应用消息推送编排）。
  - `app/agents/chat_analysis_report/`：独立 Agent 包，承载 LLM 提示词与结构化输出 schema（主题聚类、未解决问题、表扬批评）。
  - `app/api/endpoints/`：`department.py`、`staff.py`、`chat_analysis_report.py`。
  - `app/schemas/`：`department.py`、`staff.py`、`chat_analysis_report.py`。
- **新增定时任务**：`scheduler/chat_analysis/report_task.py`，09:00 触发批处理；在 `scheduler/scheduler.py:register_tasks` 中注册。
- **新增手动执行入口**：`scripts/run_chat_analysis_report.py`，支持 `--date` 参数。
- **二期（一期不做）**：`app/services/wecom_notify_service.py`、`app/utils/wecom_api_client.py`、`app/utils/wecom_token_cache.py`、`app/core/config.py` 中 `WEWORK_BOT_*` 配置项。

### 前端

- 新增 `frontend/src/api/modules/`：`department.ts`、`staff.ts`、`chat-analysis-report.ts`。
- 新增 `frontend/src/views/`：`staff/`（员工管理）、`departments/`（部门管理）、`chat-analysis/`（日报展示页）。
- 在 `frontend/src/router/index.ts` 注册三条路由，并在 `DefaultLayout.vue` 增加导航入口。

### 基础设施

- 复用现有 Redis-backed Asyncz 调度器、`AsyncSessionLocal`、`get_llm()`；不引入新中间件。
- 复用 `chat_record_days.messages_json` 与 `wecom_external_users` 的现有数据；不修改采集流程。
- **企微应用消息推送（一期不做，已设计待启用）**：报告生成成功后向企微应用消息接口推送 Markdown 摘要。一期不实现的原因是当前企微 token 权限未到位，需先向企微管理员申请。设计详见 design.md 4bis 节，凭证（Agent ID / Secret / Receivers）已预先进 `.env.development` 占位，权限到位后直接启用即可。

## 非目标（一期）

- 不做企微应用消息推送（设计已就绪，等 token 权限；详见 design.md 4bis）。
- 不做定时推送调度（推送紧随报告生成成功之后，非独立 cron 任务）。
- 不修改 `group_daily_chat_summary` 能力。
- 不引入主题分类预定义枚举（按用户决策，LLM 自由聚类）。
- 不做跨天 / 跨周期趋势分析（仅当日报告）。
- 不暴露「立即重生成」开放接口（仅手动脚本支持，避免外部触发打乱调度）。
- 不在工作时段配置上做可运营化（09:00–18:30 暂硬编码到配置项）。

