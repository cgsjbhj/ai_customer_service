# Tasks: fix-group-reply-stats-message-scope

## 1. 后端聚合重写（消息口径）

- [x] 1.1 `app/services/chat_analysis_report.py`：重写 `_aggregate_group_reply_stats`——签名改为 `(messages_groups, message_count_by_wx, distinct_by_day=False)`，删除 events 参数；遍历过滤后消息（sender_type=2 且 from_user 非空）按员工聚合，去重键 `distinct_by_day ? (CST(msgtime) 日期, roomid) : roomid`；函数内经 `StaffRepository.map_active_by_wx_user_ids` 匹配在职员工（name/department_id），未匹配姓名走消息昵称兜底 → "-"，部门名经 `_map_department_names`；返回结构与排序（回复量降序、同量企微id字典序）不变；补齐 docstring（消息口径说明）
- [x] 1.2 `app/services/chat_analysis_report.py`：日报 `process_slot` 调用点改为 `(groups_raw, message_count_by_wx)`（不再传 attribution_events）
- [x] 1.3 `app/services/chat_analysis_monthly.py`：月报调用点改为 `(month_groups, all_counts, distinct_by_day=True)`；编排注释同步（群回复量=发送消息群·日口径，不受绑定过滤）

## 2. 展示层文案

- [x] 2.1 `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：「员工群回复统计」区块月报注记更新为"回复量口径：员工在群发送过消息即计入，每个自然日每个群记 1 次，整月累加"；员工时效区块注记保持不变
- [x] 2.2 `backend/app/services/chat_report_share_html.py`：群回复统计区块（`_section_group_reply`）口径注记同步新文案；员工时效区块注记不变；`_RENDER_VERSION` bump 至 6

## 3. 测试

- [x] 3.1 `backend/tests/unit/test_chat_analysis_report_service.py`：`TestAggregateGroupReplyStats` 与 `TestGroupReplyStatsRoomDayScope` 按消息口径重写——发消息即计（无需客户提问/回复配对）、绑定群非绑定员工同样计数、同群同日记 1、跨日累计、月报群·日按 msgtime 日期、在职员工部门匹配/昵称兜底、排序回归；`StaffRepository` 打桩
- [x] 3.2 `backend/tests/unit/test_chat_analysis_monthly.py`：端到端用例改消息口径断言（整月消息 → 群·日），编排传参断言同步
- [x] 3.3 `backend/tests/unit/test_chat_report_share_html.py`：群回复统计注记文案断言更新；员工时效注记不变断言
- [x] 3.4 后端定向：`pytest tests/unit/test_chat_analysis_report_service.py tests/unit/test_chat_analysis_monthly.py tests/unit/test_chat_report_share_html.py tests/unit/test_chat_report_share_service.py -q` 通过
- [x] 3.5 快速验证模式（用户指定）：4 个受影响文件全量 113 passed；后端全量未重跑（Redis 环境性 7 个存量失败已经 stash 反证与改动无关，本次改动不触及 scheduler/webhook）
- [x] 3.6 前端全量 `npx vitest run` 通过（如涉及 ChatAnalysisView 注记断言同步更新）

## 4. 验证与运维

- [x] 4.1 只读 SQL 预演通过：汤力(tangli) 8 月群·日数 = 9（与 spec 预期一致：8-11 四群 + 8-12/23/24/25/26 各 1）、去重群数 = 6、原始消息 26 条（过滤后 message_count 口径 = 17）；正式重跑 `run_chat_analysis_monthly.py --month 2026-08 --clear` 待需求方确认窗口后执行
- [ ] 4.2 报告页/分享页抽查：群回复统计注记新文案、员工时效区块不受影响、日报视图无注记回归
- [ ] 4.3 输出测试报告，提示归档（`/opsx:archive`）
