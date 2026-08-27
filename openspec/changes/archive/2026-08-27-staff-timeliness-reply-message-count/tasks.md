# 实施任务：员工时效补充回复量/发送消息量

## 1. 后端

- [x] 1.1 `repositories/chat_analysis_report.py::aggregate_staff_timeliness`：每条 assigned/unmatched 记录新增 `reply_count` 字段（= 5 个已回复分桶之和）与 `responder_wx_user_id`（assigned 记录补回），在分桶聚合后即时计算
- [x] 1.2 `services/chat_analysis_report.py::process_slot`：新增 `_compute_staff_message_counts` 静态方法（按 wx_user_id 统计当前时段窗口内 sender_type=2 消息数）；拿到 staff_timeliness 后回填 `message_count` 到 staffs 与 unmatched_responders；`_group_staff_by_department` 透传 `reply_count`/`message_count`

## 2. 后端测试

- [x] 2.1 单测：reply_count 求和（员工 + 未匹配回复人两类记录）— `test_aggregate_staff_timeliness_reply_count_sums_buckets`
- [x] 2.2 单测：message_count 时段窗口过滤（时段内计入/时段外不计/缺失 from_user 跳过）— `TestStaffTimelinessCounts`
- [x] 2.3 `pytest tests/unit/test_chat_analysis_report_service.py` 32 项全过

## 3. 前端

- [x] 3.1 `api/modules/chat-analysis-report.ts`：`StaffTimelinessItem` 加 `reply_count`、`message_count`（number，可选）
- [x] 3.2 `views/chat-analysis/ChatAnalysisView.vue`：新增 `staffBucketOrder`（仅 5 个已回复分桶）替换原 `bucketOrder` 用于员工表；`staffTimelinessColumns` 移除「未回复」列，新增「回复量」「发送消息量」两列（fallback 0）
- [x] 3.3 `npx vue-tsc --noEmit` 通过
