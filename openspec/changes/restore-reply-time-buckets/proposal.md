## Why

8/14 的「报告补充」重构（279e316）移除了一览图 KPI 中的回复时长分桶分布（buckets），但 Markdown 渲染代码残留导致分桶表全显示 0；员工时效仅有 avg/median/P90 汇总指标，管理层无法看到每个绑定员工的回复时长细部分布。同时，当前定时任务报告仅需时效统计，三维 LLM 分析消耗大模型配额却无人消费，需要默认关闭。

## What Changes

- **恢复** `aggregate_overview` 的分桶聚合：按 `bucket` 列 group-by 计数返回 `buckets` 字典（`under_1/1_5/5_15/15_30/over_30/unanswered`，缺省补 0），Markdown 分桶表与前端一览图分桶分布表恢复有数
- **新增** 员工级细分回复时长分桶（0-5 / 5-10 / 10-15 / 15-30 / 30+ 分钟，边界归上界）：
  - `attribution_strategy.py` 新增 `REPLY_TIME_BUCKETS` / `_reply_time_bucket` / `_bucketize`；独占轨员工条目与共享轨个人首响贡献条目均新增 `reply_time_buckets` 字段
  - Markdown 报告另起一栏「二、绑定员工回复时间细分」，独占轨（按部门平铺）与共享轨各渲染一张分桶明细表（员工 × 5 分桶 × 合计已回复），后续章节重编号（原二~六 → 三~七）
  - API schema（`StaffTimelinessItem` / `SharedIndividualContrib`）与前端类型、员工时效表格同步增加分桶列（带 hover 提示）
- **关闭** 定时任务 LLM：`CHAT_ANALYSIS_LLM_ENABLED` 默认值 `True` → `False`，`.env.example` 同步为 `false`；skip_llm 模式下配对/KPI/分桶/行为数据照常生成，意图分类与三维 LLM 分析跳过

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-report-slots`：overview 聚合补回 buckets；员工时效快照新增细分分桶；Markdown 章节结构变化

## Impact

- **后端**：
  - `backend/app/repositories/chat_analysis_report.py`：`aggregate_overview` 补回 bucket group-by
  - `backend/app/services/attribution_strategy.py`：细分分桶工具 + 双轨条目新字段
  - `backend/app/services/chat_analysis_report.py`：`_render_staff_reply_buckets_md` 新增 + Markdown 章节重编号
  - `backend/app/schemas/chat_analysis_report.py`：两个条目 schema 新增 `reply_time_buckets`
  - `backend/app/core/config.py` + `backend/.env.example`：LLM 开关默认关闭
- **前端**：
  - `frontend/src/api/modules/chat-analysis-report.ts`：`OverviewKpi.buckets`、`ReplyTimeBuckets` 类型
  - `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：一览图分桶分布表、员工时效表格 5 个分桶列
- **测试**：repository（buckets 断言）、attribution（分桶断言 + 边界测试）、service（Markdown 新栏目）、前端 ChatAnalysisView spec（分桶渲染）
- **不受影响**：数据库 schema（无迁移，`bucket` 列一直在事件表）、历史报告数据（重生成后自动带分桶）
