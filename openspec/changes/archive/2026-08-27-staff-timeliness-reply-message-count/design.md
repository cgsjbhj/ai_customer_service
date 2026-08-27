# 设计：员工时效分布表补充回复量/发送消息量

## Context

`aggregate_staff_timeliness` 现按 `(staff_id, department_id, bucket)` 聚合 `ChatAnalysisReplyEvent`，输出每员工的 6 分桶计数 + 覆盖摘要。前端按 `bucketOrder` 渲染列。问题：
1. 「未回复」分桶事件 `staff_id IS NULL`，员工行该桶永远为 0，列存在无意义
2. 缺乏「该员工总共回了多少回合」与「该员工当天发了多少消息」两个直观指标

## Goals / Non-Goals

**Goals:**
- 员工时效表能直观看出回复总量与发送活跃度
- `message_count` 复用 `process_slot` 已加载的 `groups_raw`，零额外 DB 查询

**Non-Goals:**
- 不改覆盖摘要 KPI（`unanswered_event_count` 仍在卡片顶部统计）
- 不改 `BucketCounts` 数据结构与一览图分桶展示
- 不改 Markdown 报告（无员工时效表）
- 不改员工时效归属口径（谁回复算谁的）

## Decisions

### D1：reply_count 在 repo 内从分桶求和

每条 staff/unmatched 记录已有 6 分桶计数。`reply_count = under_1 + 1_5 + 5_15 + 15_30 + over_30`（不含 `unanswered`）。在 repo 聚合完分桶后即时计算，作为新字段返回，避免前端重复计算与口径漂移。

### D2：message_count 在 service 层从 groups_raw 反查

`process_slot` 已加载当日全部群的规范化消息（`groups_raw`）。在拿到 `staff_timeliness` 结果后：
1. 构建 `wx_user_id → msg_count` 映射：遍历 `groups_raw`，对 `sender_type==2` 且 `msgtime` 落在 `[slot_start_ms, slot_end_ms]` 的消息，按 `from_user` 计数
2. 对每条 staff/unmatched 记录，用其 `responder_wx_user_id` 查映射，得到 `message_count`（无 wx_user_id 或无消息 → 0）

- **为何不在 repo 查 chat_record_days**：groups_raw 是已加载、已规范化的内存数据；再查 DB 重复且增加复杂度。
- **为何按 wx_user_id 而非 staff_id**：未匹配回复人无 staff_id，但有 responder_wx_user_id；按 wx_user_id 统一映射可同时覆盖两类记录。
- **时段窗口口径**：与表的其他列（reply_count 来自 time_slot 过滤的事件）一致，用 slot 窗口过滤 msgtime，符合用户确认的「按当前时段」。

## Risks / Trade-offs

- [responder_wx_user_id 在员工主数据缺失时为 None] → message_count 为 0，与「无 wx_user_id 则为 0」规则一致
- [同一条消息可能被多个群重复计数] → 不会，from_user 在不同群是同一 userid，按 userid 聚合天然正确
- [旧报告无新字段] → 前端 fallback 0，重跑报告才有数值

## Migration Plan

1. 后端上线（纯增量字段），无 DB 迁移
2. 前端上线（fallback 兼容旧报告）
3. 历史日期需 `process_date(clear_existing=True)` 重跑才能看到准确 `message_count`（reply_count 可前端从分桶现算兼容，但为统一仍建议重跑）

## Open Questions

（无）
