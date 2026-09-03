# Tasks: fix-monthly-group-reply-count

## 1. 后端聚合口径改造

- [x] 1.1 `app/services/attribution_strategy.py`：`AttributionEvent` 追加字段 `report_date: Optional[date] = None`（dataclass 尾部默认值），补 `:ivar report_date:` 文档说明
- [x] 1.2 `app/services/chat_analysis_report.py`：`_aggregate_group_reply_stats` 增加 `distinct_by_day: bool = False` 参数——`False` 去重键 `e.roomid`（既有行为），`True` 去重键 `(e.report_date, e.roomid)`；同步更新函数 docstring 说明两种口径
- [x] 1.3 `app/services/chat_analysis_report.py`：日报 `process_slot` 构造 `AttributionEvent` 时补传 `report_date=e.report_date`
- [x] 1.4 `app/services/chat_analysis_monthly.py`：`_project_attribution_events` 投影补传 `report_date=e.report_date`；`process_month` 两处聚合调用（`_aggregate_staff_timeliness` / `_aggregate_group_reply_stats`）传 `distinct_by_day=True`
- [x] 1.5 `app/services/attribution_strategy.py`：策略抽象 `aggregate` 与独占/共享实现、`_individual_contrib` 加 `distinct_by_day: bool = False` 参数（群·日去重键），月报员工时效双轨口径统一（实施中用户确认扩展）
- [x] 1.6 `app/services/chat_analysis_report.py`：`_aggregate_staff_timeliness` / `_aggregate_unmatched` 加 `distinct_by_day` 参数并透传

## 2. 展示层口径标注

- [x] 2.1 `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：四处回复量列（exclusiveColumns/sharedContribColumns/unmatchedColumns/groupReplyColumns）改 computed，月报模式标题「回复量(群·日)」，日报保持「回复量(群)」；员工时效与群回复统计区块月报加口径注记「每个自然日每个群记 1 次，整月累加」
- [x] 2.2 `backend/app/services/chat_report_share_html.py`：表头常量改按口径生成函数，全部 renderer 加 `monthly` 参数，`render_share_html` 读 context `monthly` 传参；月报表头「回复量(群·日)」+ 口径注记，日报不变
- [x] 2.3 `backend/app/services/chat_report_share_service.py`：分享 context 注入 `monthly: time_slot == MONTH_SLOT`；`_RENDER_VERSION` bump 至 5

## 3. 测试

- [x] 3.1 `backend/tests/unit/test_chat_analysis_report_service.py`：新增 `distinct_by_day` 用例——`_aggregate_group_reply_stats` 同群跨 2 日记 2、同日同群两条事件记 1、默认参数行为回归；`_aggregate_staff_timeliness`/`_aggregate_unmatched` 同口径用例（独占/共享/未匹配表群·日）
- [x] 3.2 `backend/tests/unit/test_chat_analysis_monthly.py`：新增月报编排用例——多日多群事件落库后 `group_reply_stats_json` 与 `staff_snapshot_json` 中 `replied_room_count` 等于群·日数（不被 mock 掉聚合函数，或调整既有 mock 为透传真实实现）
- [x] 3.3 `backend/tests/unit/test_chat_report_share_html.py`：月报分享 HTML 含「回复量(群·日)」表头与口径注记（员工时效 + 群回复统计区块）；日报 HTML 保持「回复量(群)」无注记
- [x] 3.4 前端：如 `frontend/tests/unit` 存在涉及聊天分析报告列定义的测试则同步补充；无则跑全量 `npx vitest run` 回归
- [x] 3.5 后端全量：`cd backend && conda run -n ai_cus python -m pytest tests/unit/test_chat_analysis_report_service.py tests/unit/test_chat_analysis_monthly.py tests/unit/test_chat_report_share_html.py -v` 定向通过后，跑全量 pytest 对照既有存量失败清单（12 个已知失败），确认无新增失败
- [x] 3.6 前端全量：`cd frontend && npx vitest run` 通过

## 4. 验证与运维

- [x] 4.1 远程开发库只读比对验证（用户决定暂不重跑共享库）：SQL 按 (report_date, roomid) 去重统计与旧口径月报数字对照——旧口径 chenhuiilin=270/jianghongpeng=268/pengli=289，群·日重算预期 826/793/745，SQL 去重群数与旧口径完全吻合证明比对口径等价；正式刷新待运维执行 `run_chat_analysis_monthly.py --month 2026-08 --clear`
- [x] 4.2 列标题与口径注记由单测覆盖（后端 TestMonthlyReplyRoomScope 3 例 + 前端 monthly tab groupReply 用例：月报「回复量(群·日)」+注记、日报「回复量(群)」无注记、legacy context 兼容）；月报重跑后的页面人工核验留待运维刷新后进行
- [x] 4.3 输出测试报告，提示归档（`/opsx:archive`）
