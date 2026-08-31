# 变更提案：聊天分析报告 — 双轨时效过滤未分配部门员工、修复“回复群=1 消息数=0”、新增月报定时任务

## Why

业务方在使用聊天记录分析报告（绑定组口径）时提出三个问题：

1. **员工时效分布（独占 / 共享双轨）中的「未分配部门员工」数据是噪音**：这些员工未归属任何部门，不参与部门考核，出现在双轨时效表里干扰阅读；且独占轨“纯漏接”员工（经 `assigned_staff_id` 回填、事件本身无部门快照）天然全部落进未分配组，数据可信度低。业务要求移除该部分统计。
2. **2026-08-30 日报出现异常行**（张志高：回复量(群)=1、发送消息量=0、三列等待时长均为 52分40秒、超时数=1、超时率=100%、漏接=5）：既然报告认定该员工在 1 个群产生了有效回复，发送消息量却为 0，两列口径自相矛盾，考核数据不可信。
3. **缺少月度视角**：目前只有日报（day/evening 两时段），管理层需要每月 1 号自动拿到上一个月的完整数据报告（整月一整份、不分时段、只含不调用大模型的纯统计栏目），且月报数字必须能与当月各日报对上账。

## What Changes

### 一、员工时效分布（独占 / 共享双轨）移除未分配部门员工

- 后端归责策略聚合层（`app/services/attribution_strategy.py`）：独占轨丢弃 `department_id` 为空的员工条目（不再产出 `unassigned_department_staffs` 数据）；共享轨个人首响贡献补充部门归属并同样过滤无部门员工。
- 「未匹配回复人」治理表（`unmatched_responders`）与「员工群回复统计」的「未分配部门」分组保持不变（治理用途，非本次诉求范围）。
- 前端报告页与分享静态 HTML 同步删除「未分配部门员工」区块渲染；历史报告 JSON 中残留的旧数据不再展示。

### 二、修复“回复量(群)=1 但发送消息量=0”

- **根因**：配对算法的时段过滤（`chat_analysis_pairing.py` `_in_slot`）允许“问题在窗口内、回复跨出窗口”的边界跨接事件计入本时段（18:2x 提问、52 分 40 秒后 19:1x 回复 → 计入 day 时段）；而发送消息量统计（`chat_analysis_report.py` `_compute_staff_message_counts` / `_compute_bound_staff_message_counts`）按严格 `[slot_start, slot_end)` 窗口计数，把跨窗回复消息漏掉 → 回复量有 1、消息量 0。
- **修复**：两个消息计数函数的计数谓词扩展为「消息时间在时段窗口内 **或** msgid ∈ 本时段已产出事件的 reply_msgid 集合」，使“被本报告计为有效回复的消息”必然计入发送消息量，两列口径自洽。配对语义（既有 spec「窗口边界跨接」行为）不动。
- 独占轨、共享轨、员工群回复统计、未匹配回复人四处消息量同时受益。

### 三、新增月报定时任务（每月 1 号、日报任务结束后执行）

- 新增 `scheduler/chat_analysis/monthly_report_task.py`：**链式**挂接在每日聊天分析报告任务末尾 —— 当天为每月 1 号时，在日报（处理上月最后一天）完成后自动执行，从机制上保证“日报结束后”的先后顺序。
- 新增月度聚合服务 `app/services/chat_analysis_monthly.py`：从当月各日报已落库的 `chat_analysis_reply_events`（day+evening 槽）+ 当月原始群日记录聚合出**整月一整份**报告（不分三个时段）：
  - 只生成不调用大模型的栏目：一览图 KPI、员工时效分布（双轨）、员工群回复统计、行为数据分析、客户咨询量 TOP；LLM 栏目（诉求/服务效果/产品问题）不生成。
  - 口径与日报对应：事件类指标 = 当月各日报事件并集的 SQL 聚合（等价于日报数字按月求和，含边界跨接的既有多计语义）；消息量按“逐日逐槽重放日报计数口径（窗口 ∪ 边界回复集）”求和，并与日报存量 JSON 求和结果做核对告警。
- 存储复用 `chat_analysis_reports` 表：`time_slot="month"`、`report_date=上月最后一天`，不落月度事件流水；`clear_by_date` 排除 month 槽，防止日报重生成误删月报。
- 推送：月报生成成功后复用分享链接签发（`create_or_reuse(月末日期, "month")`）+ 企微 markdown 推送（受 `REPORT_SHARE_AUTO_PUSH` 开关控制）；每日 08:30 日报推送任务排除 month 槽，避免月报链接混入日报推送。
- 分享页与 `SLOT_LABELS` 支持 `month` 槽标签「月报（整月）」。

## Capabilities

### New Capabilities

- `chat-analysis-monthly-report`：月报定时生成（1 号、日报后链式）、纯统计栏目范围、整月单份口径、与日报对应性、month 槽存储与幂等、企微推送。

### Modified Capabilities

- `staff-timeliness-reporting`：「无部门员工可见」需求反向调整为「未分配部门员工不纳入双轨统计」（独占 + 共享两轨）；「发送消息量为时段全量消息」需求补充“含跨窗边界回复消息”口径。
- `staff-group-reply-stats`：「发送消息总数统计」需求补充“含跨窗边界回复消息”口径（与员工时效一致）。
- `chat-report-share`：「每日定时推送分享链接」需求明确排除 month 槽（月报有自己的推送通道与时点）。

## Impact

**后端（`/backend`）**

- `app/services/attribution_strategy.py` — 独占/共享两轨部门过滤；`unassigned_department_staffs` 恒为空列表（字段保留兼容历史 JSON）。
- `app/services/chat_analysis_report.py` — 两个消息计数函数新增 `extra_reply_msgids` 参数；`process_slot` 传入本时段事件 reply_msgid 集合；`SLOT_LABELS` 增加 month 标签。
- `app/services/chat_analysis_monthly.py` — 新文件：月度聚合编排服务。
- `app/repositories/chat_analysis_report.py` — `clear_by_date` 排除 month 槽；新增月度事件/KPI/咨询量区间查询方法。
- `scheduler/chat_analysis/report_task.py` — 日报任务末尾链式触发月报（1 号）。
- `scheduler/chat_analysis/monthly_report_task.py` — 新文件：月报任务入口（生成 + 推送编排）。
- `scheduler/chat_analysis/share_push_task.py` — 每日推送排除 month 槽。
- `app/services/chat_report_share_html.py` — 删除时效分布「未分配部门员工」表渲染（独占轨）。
- 测试：`tests/unit/test_attribution_strategy.py`、`tests/unit/test_chat_analysis_report_task.py`、新增月度服务/任务单测、分享页 HTML 断言同步。

**前端（`/frontend`）**

- `src/views/chat-analysis/ChatAnalysisView.vue` — 删除独占轨「未分配部门员工」区块（明细表 + 分桶矩阵行）。
- `src/api/modules/chat-analysis-report.ts` — `unassigned_department_staffs` 类型调整（可空/移除）。

**不涉及**：数据库表结构变更（无 Alembic 迁移）、API 契约破坏性变更、前端月报页签（月报经分享链接查看，见 design 非目标）。
