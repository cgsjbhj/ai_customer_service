# 任务清单：chat-report-timeliness-fixes-and-monthly

## 1. 后端 — 双轨时效移除未分配部门员工（需求一）

- [x] 1.1 `app/services/attribution_strategy.py`：`ExclusiveAttribution.aggregate` 在 `_group_by_department` 前丢弃 `department_id is None` 的员工条目；`unassigned_department_staffs` 保留字段、恒为 `[]`；更新 docstring 说明过滤口径
- [x] 1.2 `app/services/attribution_strategy.py`：`_individual_contrib`（共享轨）条目补 `department_id`（answered 事件部门快照首个非空值）并丢弃无部门员工；同步更新 docstring
- [x] 1.3 `app/services/chat_report_share_html.py`：删除独占轨「未分配部门员工」表渲染分支（明细表与相关行构造）
- [x] 1.4 单测 `tests/unit/test_attribution_strategy.py`：新增用例 —— 独占轨无部门员工不出现在 departments/unassigned；纯漏接（仅 assigned_staff_id）员工被过滤；共享轨无部门首响员工被过滤；有部门员工不受影响
- [x] 1.5 单测 `tests/unit/test_chat_report_share_html.py`：断言分享页不再出现「未分配部门员工」标题/分组

## 2. 后端 — 修复“回复量(群)=1 但发送消息量=0”（需求二）

- [x] 2.1 `app/services/chat_analysis_report.py`：`_compute_staff_message_counts` 与 `_compute_bound_staff_message_counts` 增加 `extra_reply_msgids: Optional[Set[str]]` 参数，计数谓词扩展为「窗口内 OR msgid ∈ extra_reply_msgids」（sender_type=2 与绑定集合过滤保持不变），docstring 说明边界跨接口径
- [x] 2.2 `process_slot`：步骤 4 聚合前从本时段 `events` 收集 `{e.reply_msgid for e in events if e.reply_msgid}`，传入两个计数函数
- [x] 2.3 单测：新增/扩展 `tests/unit/`（或既有 service 单测文件）—— 构造“18:2x 提问、19:1x 跨窗回复”的群消息，断言 `_compute_bound_staff_message_counts`/`_compute_staff_message_counts` 计入该回复消息；`extra_reply_msgids=None` 时行为不变（回归）
- [x] 2.4 集成测试 `tests/integration/test_chat_analysis_report_api.py`（或新增）：process_slot 全链路断言独占轨该员工 `replied_room_count=1` 且 `message_count=1`；群回复统计 `message_count` 同步正确

## 3. 后端 — 月报聚合服务（需求三）

- [x] 3.1 `app/repositories/chat_analysis_report.py`：`clear_by_date` 两条 DELETE 增加 `time_slot != 'month'` 条件并更新 docstring；新增月度查询 —— `list_month_events(start_date, end_date, slots=("day","evening"))`、`aggregate_overview_range(start, end, slots)`、`aggregate_customer_volume_range(start, end, slots, top_n)`、`delete_month_report(report_date)`（窄口径删除 (report_date, "month") 行）
- [x] 3.2 新建 `app/services/chat_analysis_monthly.py`：`ChatAnalysisMonthlyService.process_month(month_start: date) -> str` —— 加载当月事件并集；逐日逐槽重放消息量（窗口 ∪ 该槽事件 reply_msgid 集，逐槽绑定解析，与日报同函数）；复用归责策略聚合双轨时效与群回复统计；行为数据用整月原始消息；写回 `time_slot="month"`、`report_date=月末` 报告行（先定向删旧再建，status 全程 generating→succeeded/failed）
- [x] 3.3 对应性核对：`process_month` 末尾把重放消息量与当月日报存量 JSON（staff_snapshot/group_reply_stats 按 wx 求和）比对，不一致输出 warning 结构化日志
- [x] 3.4 `app/services/chat_analysis_report.py`：`SLOT_LABELS` 增加 `"month": "月报（整月）"`（不动 `TIME_SLOTS`）
- [x] 3.5 单测（新增 `tests/unit/test_chat_analysis_monthly.py`）：
  - 月报 KPI/咨询量 = 当月各槽事件聚合（含跨槽边界双计的对应性）
  - 双轨时效聚合沿用 D1 过滤与 D2 消息量口径
  - LLM 栏目字段为空/缺省
  - 幂等：重复 process_month 重建同一 (月末, "month") 行且不触碰日报槽
  - `clear_by_date` 不删 month 行

## 4. 后端 — 月报调度与推送（需求三）

- [x] 4.1 新建 `scheduler/chat_analysis/monthly_report_task.py`：`run_monthly_chat_analysis_report(ctx)` —— 计算上月区间、调用 `process_month`；succeeded 且 `REPORT_SHARE_AUTO_PUSH` 开启时 `create_or_reuse(月末, "month")` + `send_markdown_to_configured` 推送月报内容；推送失败仅告警
- [x] 4.2 `app/services/chat_report_share_service.py`：新增 `build_monthly_push_content(share_url, year, month)` markdown 构造（复用既有 push 函数风格）
- [x] 4.3 `scheduler/chat_analysis/report_task.py`：日报主逻辑完成后，`today.day == 1` 时链式调用 `run_monthly_chat_analysis_report(ctx)`，独立 try/except 包裹（失败记日志不影响日报结果）；docstring 说明链式触发
- [x] 4.4 `scheduler/chat_analysis/share_push_task.py`：`list_succeeded_by_date` 结果过滤 `time_slot == "month"`，docstring 注明月报走自身推送
- [x] 4.5 单测 `tests/unit/test_chat_analysis_report_task.py`：非 1 号不触发月报；1 号触发且日报异常不影响月报调用（或反之月报异常不污染日报）；`test_scheduler.py` 注册清单不新增 cron 任务
- [x] 4.6 分享服务单测：slot="month" 的 context 构建（slot_label=月报（整月）、空模块省略）；月报推送内容构造

## 5. 前端 — 移除双轨“未分配部门”渲染（需求一）

- [x] 5.1 `src/views/chat-analysis/ChatAnalysisView.vue`：删除 `exclusiveBucketRows` 中 unassigned 行拼装、模板中「未分配部门员工」`dept-group` 区块（592-594 行附近）
- [x] 5.2 `src/api/modules/chat-analysis-report.ts`：`unassigned_department_staffs` 类型调整为可空（`StaffTimelinessItem[] | undefined` 兼容空字段）或按后端恒空语义更新注释
- [x] 5.3 vitest：若存在 ChatAnalysisView 相关组件测试则同步；至少保证 `npx vue-tsc --noEmit`（type-check）通过
- [x] 5.4 红线自查：前端仅改 `/frontend`，不触碰 `/backend`

## 6. 回归与验收

- [x] 6.1 后端定向测试：`cd backend && .venv/bin/python -m pytest tests/unit/test_attribution_strategy.py tests/unit/test_chat_analysis_report_task.py tests/unit/test_chat_analysis_monthly.py tests/unit/test_chat_report_share_html.py tests/integration/test_chat_analysis_report_api.py -v`（本机 conda ai_cus 环境等价命令）
- [x] 6.2 后端全量：`cd backend && .venv/bin/python -m pytest`（存量 12 个已知失败之外零新增失败）
- [x] 6.3 前端：`cd frontend && npx vitest run` 全部通过；`yarn type-check` 通过
- [x] 6.4 验证 8/30 案例：对 2026-08-30 重跑日报（day/evening），确认张志高行 `回复量(群)=1` 时 `发送消息量≥1`，且双轨表无未分配部门分组
- [x] 6.5 验证月报（生成/对应性本地真数据已验；企微推送待生产环境验证）：手动触发/模拟 1 号链式调用，生成 8 月月报 —— 整月单份、无 LLM 栏目、KPI 与 8 月各日报求和一致、推送消息含分享链接
- [x] 6.6 输出测试报告并提示用户归档（/opsx:archive）

## 7. 追加（2026-08-31）：月报手动执行入口与 clear 参数

- [x] 7.1 `ChatAnalysisMonthlyService.process_month` 增加 `clear_existing: bool = True` 参数：True 定向删除既有月报行重建（清除已有记录）；False 复用既有行（幂等）
- [x] 7.2 `run_monthly_chat_analysis_report` 定时口径固定 `clear_existing=True`（生成前清除既有月报记录，仅 month 槽不触碰日报）
- [x] 7.3 推送逻辑抽出为 `push_monthly_report(db, month_start)` 供任务与脚本共用
- [x] 7.4 新增手动脚本 `scripts/run_chat_analysis_monthly.py`：`--month YYYY-MM`（默认上个月）、`--clear`（清除既有月报重建）、`--push`（无视开关直接推送）
- [x] 7.5 单测：clear 两分支、任务 clear 参数传递、脚本参数解析（22 用例通过）
- [x] 7.6 本地真实验证：手动生成 8 月月报（37813 回合，total_turns/answered 与日报事件 SQL 求和一致）；重跑 8/30 day 槽后张志高 rooms=1 msgs=1、全口径无"回复群≥1 消息量=0"异常、双轨无未分配部门分组

## 8. 追加（2026-08-31）：修复月报行泄漏进报告页时段下拉

- [x] 8.1 现象：月报落库 (2026-08-31, month) 后，`/chat-analysis/dates` 把仅含月报的 8/31 也返回 → 前端选中该日期时段下拉为空（SLOT_OPTIONS 无 month）且按 day 请求 404
- [x] 8.2 修复：`list_success_date_slots` 增加 `time_slot != 'month'` 条件（月报经分享链接查看，不进日报视图）
- [x] 8.3 回归测试：`test_list_success_date_slots_excludes_month`；本地真数据验证 dates 列表 96 对、无 month 泄漏、最新回到 (8/30, day)

## 9. 追加（2026-08-31）：报告页 日报/月报 Tab（页内查看月报）

- [x] 9.1 后端：`ChatAnalysisReportRepository.list_success_month_reports()` + `POST /chat-analysis/monthly-dates` 端点（返回月份+月末日期，倒序）
- [x] 9.2 前端 api 模块：`TimeSlot` 扩展 `'month'`（SLOT_OPTIONS 不变）、新增 `MonthlyReportDate` 类型与 `getMonthlyReportDates()`
- [x] 9.3 `ChatAnalysisView.vue`：顶部 日报/月报 Tab（n-radio-group）；月报模式月份选择器 + 复用现有加载链路（selectedDate=月末日期、selectedSlot='month'，module-status 对 LLM 栏目恒空 → 按需加载自动跳过）
- [x] 9.4 月报模式仅渲染纯统计栏目（一览图/员工时效/群回复/行为数据/咨询量，编号重排一~五）；超时会话清单与三个 LLM 栏目 v-if 隐藏
- [x] 9.5 月报无数据空态「暂无已生成的月报」；切回日报恢复选中值重新加载
- [x] 9.6 测试：后端 monthly-dates 集成测试 ×2（10 通过）；前端组件测试 +2（Tab 切换/月报栏目裁剪/空态/切回，全量 102 通过）；vue-tsc 通过
