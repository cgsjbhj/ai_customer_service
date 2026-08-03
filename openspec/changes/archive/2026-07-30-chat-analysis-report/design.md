# 聊天记录分析报告 — 技术设计

## 1. 约束

- 严格分层：`endpoints → services → repositories → models`；endpoint 仅做参数解析，service 编排业务，repository 纯 CRUD/聚合，agent 独立成包承载 LLM。
- 所有新模型继承 `Base`（含 `id` / `created_at` / `updated_at` / `is_deleted`），查询经 `ActiveQuery` 自动过滤逻辑删除。
- 业务 API 全部 POST，统一响应 `{code, msg, data}`，受全局认证保护；错误经 `AppException` + `ErrorCode`。
- 异步上下文中禁止同步阻塞 I/O；LLM 调用走 `get_llm().ainvoke(...)`。
- 多群分析按群独立失败隔离；单个群的 LLM 失败不得阻塞整体报告。

## 2. 数据模型

### 2.1 `departments`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | SERIAL | PK | — |
| `name` | VARCHAR(64) | NOT NULL, UNIQUE | 部门名称 |
| `code` | VARCHAR(32) | NULL | 部门代码（可选） |
| `sort_order` | INTEGER | NOT NULL DEFAULT 0 | 展示排序 |
| `is_active` | BOOLEAN | NOT NULL DEFAULT TRUE | 启停 |
| `id/created_at/updated_at/is_deleted` | — | 继承 Base | — |

索引：`ix_departments_name`；唯一约束：`uq_departments_name`。

### 2.2 `staffs`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | SERIAL | PK | — |
| `wx_user_id` | VARCHAR(255) | NOT NULL, UNIQUE | 企微 userid，关联 `chat_record_days.messages_json.from_user` |
| `name` | VARCHAR(64) | NOT NULL | 员工姓名 |
| `department_id` | INTEGER | FK → `departments.id` ON DELETE RESTRICT | 部门归属 |
| `is_active` | BOOLEAN | NOT NULL DEFAULT TRUE | 是否在职 |
| `employee_no` | VARCHAR(64) | NULL | 工号（可选） |
| `joined_at` | DATE | NULL | 入职日期（可选） |
| `remark` | VARCHAR(255) | NULL | 备注 |
| `id/created_at/updated_at/is_deleted` | — | 继承 Base | — |

索引：`ix_staffs_department_id`、`ix_staffs_name`；唯一约束：`uq_staffs_wx_user_id`；外键：`fk_staffs_department`。

> 与 `wecom_external_users` 的关系：`staffs` 独立维护，不外键依赖 `wecom_external_users`。运营新增员工时，前端可拉 `wecom_external_users.user_type=2` 列表做下拉选择辅助，但提交时只写 `staffs`。

### 2.3 `chat_analysis_reports`（报告头，一行/天）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | SERIAL | PK | — |
| `report_date` | DATE | NOT NULL, UNIQUE | 报告日期（前一日） |
| `status` | VARCHAR(16) | NOT NULL DEFAULT 'pending' | pending/generating/succeeded/failed/stale |
| `source_fingerprint` | VARCHAR(64) | NOT NULL | 基于"扫描到的全部群日源消息"计算的稳定 SHA-256 |
| `scan_window_start` | TIMESTAMPTZ | NOT NULL | 扫描下界（前一日 00:00:00 上海时区） |
| `scan_window_end` | TIMESTAMPTZ | NOT NULL | 扫描上界（前一日 23:59:59 上海时区） |
| `overview_json` | JSON | NULL | 一览图 KPI |
| `staff_snapshot_json` | JSON | NULL | 员工时效分布快照（按部门分组） |
| `customer_volume_json` | JSON | NULL | 客户咨询量 TOP N |
| `topics_json` | JSON | NULL | 主题分布（LLM 自由聚类后聚合） |
| `unresolved_json` | JSON | NULL | 未解决问题转需求 |
| `compliments_json` | JSON | NULL | 表扬/批评分析 |
| `model_name` | VARCHAR(255) | NULL | 实际模型 |
| `prompt_version` | VARCHAR(32) | NOT NULL DEFAULT 'v1' | 提示词版本 |
| `retry_count` | INTEGER | NOT NULL DEFAULT 0 | 当前指纹失败次数 |
| `last_error` | TEXT | NULL | 安全失败原因（异常类名/标记） |
| `generated_at` | TIMESTAMPTZ | NULL | 生成完成时间 |
| `id/created_at/updated_at/is_deleted` | — | 继承 Base | — |

索引：`ix_chat_analysis_reports_report_date`、`ix_chat_analysis_reports_status`；唯一约束：`uq_chat_analysis_reports_report_date`。

### 2.4 `chat_analysis_reply_events`（事件流水，一行/每条客户问）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | SERIAL | PK | — |
| `report_date` | DATE | NOT NULL | 关联报告日期 |
| `roomid` | VARCHAR(255) | NOT NULL | 群 ID |
| `room_name` | VARCHAR(255) | NULL | 群名快照 |
| `customer_wx_user_id` | VARCHAR(255) | NOT NULL | 客户企微 userid |
| `customer_name` | VARCHAR(255) | NULL | 客户名（来自 wecom_external_users） |
| `question_msgid` | VARCHAR(255) | NOT NULL | 客户问题消息 ID |
| `question_msgtime` | BIGINT | NOT NULL | 客户问题消息时间（毫秒） |
| `question_content` | TEXT | NULL | 客户问题文本（便于前端列表展示） |
| `reply_msgid` | VARCHAR(255) | NULL | 回复消息 ID（未回复时为 NULL） |
| `reply_msgtime` | BIGINT | NULL | 回复消息时间（毫秒） |
| `reply_duration_seconds` | INTEGER | NULL | 回复时长（秒）；未回复为 NULL |
| `responder_type` | SMALLINT | NULL | 回复人类型：1=机器人 / 2=员工 / NULL=未回复 |
| `staff_id` | INTEGER | NULL | FK → `staffs.id`（仅当 responder_type=2 且 wx_user_id 命中员工表） |
| `staff_name` | VARCHAR(64) | NULL | 员工姓名快照 |
| `department_id` | INTEGER | NULL | FK → `departments.id`（冗余，便于 SQL 聚合） |
| `bucket` | VARCHAR(16) | NOT NULL | under_1/1_5/5_15/15_30/over_30/unanswered |
| `id/created_at/updated_at/is_deleted` | — | 继承 Base | — |

索引：`ix_chat_analysis_reply_events_report_date`、`ix_chat_analysis_reply_events_staff_id`、`ix_chat_analysis_reply_events_department_id`、`ix_chat_analysis_reply_events_customer_wx_user_id`、`ix_chat_analysis_reply_events_bucket`。

> 设计要点：
> - 事件表冗余存 `staff_name` / `department_id` / `customer_name` / `room_name`，避免报告查询时多表 JOIN；这些是生成时刻的快照，员工后续改名/换部门不影响历史报告。
> - `report_date` 上不建外键，由 service 层保证一致；逻辑删除继承 Base。

## 3. 算法层

### 3.1 配对算法（`ReplyPairingService`）

- 输入：单群按 `msgtime` 升序的规范化消息列表。
- 输出：`List[ReplyEvent]`。
- 边界：
  - 客户连续发言仅首条触发回合。
  - 回复人类型 `sender_type ∈ {1,2}` 视为有效回复。
  - 客户消息触发后 15 分钟内无回复 → `unanswered`。
  - 客户消息在群内最后一条且无后续回复 → `unanswered`。
  - 群首条就是员工消息（无前置客户问）→ 不产生事件。
  - 时长落在桶边界（如恰好 60s）→ 归入下界桶（60s 入 `1_5`）。

实现位置：`app/services/chat_analysis_report.py` 内 `ReplyPairingService` 类，纯函数式、可独立单测，不依赖 DB。

### 3.2 报告编排（`ChatAnalysisReportService`）

```
process_date(report_date):
  1. 加载 report_date 全部群日消息（chat_record_days.messages_json）
     - 仅 is_deleted=0 的记录
     - 源消息 SHA-256 指纹
  2. 幂等检查：同指纹 succeeded → 跳过；stale/failed/不存在 → 继续
  3. 状态 → generating，commit
  4. 对每个群执行 ReplyPairingService → 收集事件
  5. 批量写入 chat_analysis_reply_events（先清同 report_date 旧事件）
  6. 对每个群调 LLM Agent（主题、未解决、表扬批评）→ 跨群聚合
  7. 计算一览图 KPI、员工/部门时效分布、客户咨询量 TOP N
  8. 写回 chat_analysis_reports 各 JSON 字段 + status=succeeded
  9. 单群 LLM 失败：仅记入 last_error 字段、对应 JSON 段为空，不影响报告整体成功
```

幂等：`source_fingerprint` 不变且 `status=succeeded` 直接返回 `skipped`。

### 3.3 LLM Agent（`app/agents/chat_analysis_report/`）

- `prompts.py`：SYSTEM_PROMPT、UNRESOLVED_PROMPT、COMPLIMENT_PROMPT、TOPIC_PROMPT、`PROMPT_VERSION = "v1"`。
- `schemas.py`：`TopicCluster`、`UnresolvedIssue`、`ComplimentCriticism`（pydantic）。
- 按 5.2 决策：**按群分析后聚合**。
  - 每个群 → 一次 LLM 调用，输出该群的主题分布、未解决问题、表扬/批评。
  - 跨群聚合：
    - 主题：对每个群产出的主题词列表再做一次 LLM 合并（CONSOLIDATION_PROMPT），输出全局 TOP 主题分布。
    - 未解决问题：直接拼接所有群的未解决项。
    - 表扬/批评：按员工 wx_user_id 聚合计数。
- 证据约束：所有 LLM 输出的 `evidence_message_ids` 必须在该群消息中存在（同 `group_daily_chat_summary` 证据校验范式）。

## 4. 定时任务

`scheduler/chat_analysis/report_task.py`：

```
async def daily_chat_analysis_report():
    today_shanghai = now_shanghai().date()
    target = today_shanghai - timedelta(days=1)
    async with AsyncSessionLocal() as db:
        repo = ChatAnalysisReportRepository(db)
        reclaimed = await repo.reclaim_stale_generating(before=utc_now() - timedelta(hours=2))
        if reclaimed: await db.commit()
        service = ChatAnalysisReportService(db)
        outcome = await service.process_date(target)
    # 报告成功后推送企微应用消息（推送失败不阻塞报告本身）
    if outcome == "succeeded":
        async with AsyncSessionLocal() as db:
            report = await ChatAnalysisReportRepository(db).get_by_date(target)
            if report:
                try:
                    await WecomNotifyService().send_report_summary(report)
                except Exception as exc:
                    logger.warning("聊天分析报告推送失败 date=%s error=%s", target, type(exc).__name__)
```

`scheduler/scheduler.py:register_tasks` 新增：

```python
scheduler.add_task(
    daily_chat_analysis_report,
    trigger="cron",
    hour="9",
    minute="0",
    id="daily_chat_analysis_report",
    replace_existing=True,
    name="每日聊天记录分析报告",
)
```

> 推送在调度任务而非 service 内部触发：保持 service 单一职责（生成报告），推送作为调度侧的副作用层，便于后续替换为其他渠道（邮件/IM）而不动 service。

## 4bis. 企微应用消息推送

### 4bis.1 配置（`app/core/config.py` 新增字段）

```
WEWORK_BOT_AGENT_ID: str        # 应用 Agent ID（aibME5uraorAPDiHkck4kjQ9fAHK6qrhLfn）
WEWORK_BOT_SECRET: str           # 应用 Secret（2j1VjHUdekYX07mDnTzrMe4URA7MQTDxNOIVfvKoWnU）
WEWORK_BOT_RECEIVERS: List[str]  # 接收人 userid 列表，["@all"] 表示全员
```

复用既有 `WEWORK_CORPID`（已存在）。`access_token` 由 token service 内部缓存（同 corpid+secret 单例，7200s 有效期，到期前 5 分钟主动刷新）。

### 4bis.2 分层

```
app/services/wecom_notify_service.py     # 业务编排：拼装 markdown 内容、调 token service、调 client
app/utils/wecom_token_cache.py           # access_token 内存缓存（带过期）
app/utils/wecom_api_client.py            # httpx.AsyncClient 封装：gettoken / message.send
```

> 严格分层：notify service 编排业务（拼装内容），api client 只管 HTTP（拿 token/发消息），token cache 只管缓存。三者单向依赖。

### 4bis.3 推送内容（Markdown）

```
## ${report_date} 聊天分析报告已生成

**一览**: 回合数 ${turns} | 平均回复 ${avg_sec}s | 未回复 ${unanswered}

**回复时效 TOP 3 慢**:
1. ${name} (${dept}) - 平均 ${sec}s
2. ...

**高频主题 TOP 3**:
1. ${topic} (${count})
2. ...

**待转需求 TOP 3**:
1. ${issue}
2. ...

[查看完整报告](${FRONTEND_BASE_URL}/chat-analysis?date=${report_date})
```

### 4bis.4 失败处理

- access_token 获取失败 → 抛 `WecomNotifyError`，调度层捕获、warning 日志，不重试。
- 单次推送 HTTP 异常 → 同上。
- 推送**不参与报告状态机**：报告已 succeeded，推送失败不回滚、不标 stale，下次任务只重新生成报告，不重推旧报告。

## 5. API

### 5.1 员工/部门维护（CRUD）

- `POST /staff/list` 分页列表
- `POST /staff/create` `POST /staff/update` `POST /staff/delete`
- `POST /departments/list` `POST /departments/create` `POST /departments/update` `POST /departments/delete`

请求/响应 schema 见 `app/schemas/`，命名遵循现有项目风格。

### 5.2 日报查询

- `POST /chat-analysis/dates`：返回已有报告的日期列表。
- `POST /chat-analysis/overview`：body `{ report_date }` → 一览图 KPI。
- `POST /chat-analysis/staff-timeliness`：body `{ report_date, department_id? }` → 员工时效分布。
- `POST /chat-analysis/customer-volume`：body `{ report_date, top_n? }` → 客户咨询量。
- `POST /chat-analysis/topics`：body `{ report_date }` → 主题分布。
- `POST /chat-analysis/unresolved`：body `{ report_date }` → 未解决问题。
- `POST /chat-analysis/compliments`：body `{ report_date }` → 表扬/批评。
- `POST /chat-analysis/timeout-conversations`：body `{ report_date, bucket_filter? }` → 超 15 分钟（含 15_30、over_30、unanswered）会话列表，支持分页，返回 `question_msgid` / `reply_msgid` 便于前端跳转原始记录。

所有端点受全局认证保护。

## 6. 前端

- 路由：`/staff` `/departments` `/chat-analysis`，挂 `DefaultLayout` 子路由。
- 导航：在 `DefaultLayout.vue` 侧边栏新增"员工管理"、"部门管理"、"聊天分析报告"。
- 日报页布局：顶部日期切换 + 七个分块卡片，对应模块 1–8（其中模块 2/3 合并展示在"时效分析"卡）。
- API 模块：`api/modules/staff.ts`、`department.ts`、`chat-analysis-report.ts`。

## 7. 错误处理与状态机

- LLM 输出校验失败（pydantic ValidationError）：本段 JSON 置空、记录 `last_error="invalid_model_output"`，整体仍可 `succeeded`。
- LLM 调用异常（网络/超时）：service 层捕获，本段置空、`last_error=异常类名`。
- 单群失败：仅影响该群对应的 LLM 段，不影响事件表已落库的时效数据。
- 整体异常（DB down 等）：`status=failed`，`retry_count += 1`，下次任务重试，超过 3 次同指纹不再重试。

## 8. 测试策略

- **Repository 单测**：CRUD、聚合查询、幂等、stale 回收、逻辑删除隔离。
- **算法单测**（`ReplyPairingService`）：
  - 正常配对、客户连发、机器人回复、超时未回复、群尾客户消息、空群、单消息群、桶边界值。
- **Service 单测**：
  - 报告状态机（pending→generating→succeeded/failed）、幂等跳过、指纹变化触发重算、单群 LLM 失败不阻塞整体、retry 上限。
- **LLM Agent 单测**：mock `get_llm()`，覆盖正常输出、非法 JSON、证据校验、跨群聚合。
- **API 集成测试**：认证、参数校验、未生成（404）、不存在（404）、各分块查询正常路径。
- **调度单测**：cron 注册、补偿回收、幂等。
- **前端单测**：API 模块请求/响应、关键组件渲染。

## 9. 分层归属一览

| 文件 | 层 | 职责 |
|---|---|---|
| `app/api/endpoints/staff.py` 等 | endpoint | 参数解析、调 service |
| `app/services/staff.py` 等 | service | 业务编排 |
| `app/repositories/staff.py` 等 | repository | CRUD + 聚合查询 |
| `app/models/*.py` | model | ORM 定义 |
| `app/schemas/*.py` | schema | pydantic 契约 |
| `app/agents/chat_analysis_report/` | agent | LLM 提示词与结构化输出 |
| `scheduler/chat_analysis/report_task.py` | scheduler | 09:00 触发批处理 |
| `scripts/run_chat_analysis_report.py` | script | 手动 CLI 入口 |
| `frontend/src/views/chat-analysis/` 等 | frontend | 展示页 |
