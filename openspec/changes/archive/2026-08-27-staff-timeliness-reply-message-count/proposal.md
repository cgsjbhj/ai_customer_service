# 员工时效分布表：补回复量/发送消息量、移除未回复列

## Why

「二、员工时效分布（按部门）」表当前只展示 6 个回复时长分桶（含「未回复」），运营难以一眼看出每位员工的回复总量与活跃度（发送消息总量），需要心算分桶之和；而「未回复」列对员工行无意义（未回复事件不归属任何员工），反而占位误导。

## What Changes

- 移除员工时效表的「未回复」列（仅前端展示层移除；`unanswered` 仍保留在一览图 KPI、覆盖对账与 `BucketCounts` 数据结构中）
- 新增「回复量」列：该员工/未匹配回复人在当前时段内的已回复回合数（= `under_1 + 1_5 + 5_15 + 15_30 + over_30` 分桶之和）
- 新增「发送消息量」列：该员工/未匹配回复人在当前时段窗口内发出的 `sender_type=2` 全部消息数（独立于配对事件，反映整体活跃度）
- 后端 `aggregate_staff_timeliness` 每条员工/未匹配回复人记录新增 `reply_count` 与 `message_count` 两字段
- Markdown 报告不含员工时效表，本次不涉及 Markdown 改动

## Capabilities

### New Capabilities

- `staff-timeliness-extra-metrics`: 员工时效聚合补充回复量、发送消息量两个指标；前端表展示调整

### Modified Capabilities

（无 — `openspec/specs/` 下无员工时效相关主 spec）

## Impact

- **后端**：
  - `app/repositories/chat_analysis_report.py::aggregate_staff_timeliness` — 每条记录新增 `reply_count`（repo 内从分桶求和）
  - `app/services/chat_analysis_report.py::process_slot` — 用已加载的 `groups_raw` 构建 `wx_user_id → 当前时段消息数` 映射，回填 `message_count` 到 staff/unmatched 记录
  - 无 DB schema 变更，无新依赖
- **前端**：
  - `src/api/modules/chat-analysis-report.ts` — `StaffTimelinessItem` 加 `reply_count`、`message_count`
  - `src/views/chat-analysis/ChatAnalysisView.vue` — `staffTimelinessColumns` 移除 `unanswered` 列，新增「回复量」「发送消息量」两列
- **兼容性**：旧报告 JSON 无新字段，前端 fallback `0`；需重跑报告才出准确数值
- **测试**：后端补 pytest 单测（reply_count 求和、message_count 时段窗口过滤、未匹配回复人同样回填），前端 type-check
