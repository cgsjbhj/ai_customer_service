# 设计：聊天分析报告 — 双轨时效过滤、消息量口径修复、月报定时任务

## Context

聊天分析报告现状（关键代码定位）：

- **报告编排**：`app/services/chat_analysis_report.py` `ChatAnalysisReportService.process_slot` 按日按时段（day 09:00-18:30 / evening 18:30-24:00）生成报告；`process_date` 默认只跑 day + evening 两槽。
- **配对**：`app/services/chat_analysis_pairing.py` `ReplyPairingService.pair` → `_in_slot`（159-173 行）允许「question 或 reply 任一落在窗口内」的**窗口边界跨接**事件；绑定群只认有效回复人集合内的回复。
- **消息量统计**：`chat_analysis_report.py` `_compute_staff_message_counts`（全群口径）/ `_compute_bound_staff_message_counts`（绑定群口径）均按严格 `[slot_start_ms, slot_end_ms)` 窗口统计 `sender_type=2` 消息。
- **员工时效双轨**：`app/services/attribution_strategy.py` — `ExclusiveAttribution.aggregate`（已回复归个人 + 漏接归 `assigned_staff_id`）与 `SharedAttribution.aggregate`（首响归属 + 团队漏接）产出 `staff_snapshot_json`；独占轨 `_group_by_department` 把 `department_id=None` 的员工单列为 `unassigned_department_staffs`；共享轨 `_individual_contrib` 条目**不携带部门**、不过滤。
- **调度**：`backend/scheduler/` 独立进程（asyncz + RedisStore），`@task` 装饰器注册；每日聊天分析报告任务 `daily_chat_analysis_report` 03:00 处理前一日（clear_existing 重生成）；每日 08:30 `daily_chat_report_share_push` 签发并推送前一日报告分享链接（`REPORT_SHARE_AUTO_PUSH` 开关）。
- **存储**：`chat_analysis_reports`（唯一键 report_date+time_slot，六类 JSON 列）+ `chat_analysis_reply_events`（配对事件流水，冗余 staff/department/responsibility_mode 快照）。`ChatAnalysisReportRepository.clear_by_date` 按 report_date **硬删除该日全部槽**报告与事件。
- **分享**：`chat_report_share_service.py` 按 (date, slot) 签发/复用 token 渲染静态 HTML；`slot_label = SLOT_LABELS.get(time_slot, time_slot)`。

### 需求 2 根因分析（8/30 张志高行）

该行数据形态：回复量(群)=1、发送消息量=0、平均/中位/P90 等待均为 52分40秒（3160 秒 > 超时阈值 → 超时数=1、超时率=100%）、漏接=5。

复现链路（day 时段，窗口 09:00-18:30）：

1. 客户在 **18:2x** 提问（question 在 day 窗口内）；绑定员工张志高在约 52 分 40 秒后（**19:1x，已进入 evening 窗口**）回复。
2. day 时段处理时，`_in_slot` 判定“question 在窗口内” → 产出 day 槽事件：回复量(群)+1、时长 3160s、超时。
3. 同一条回复消息在 `_compute_bound_staff_message_counts` 中因 `msgtime >= slot_end_ms` 被**严格窗口**过滤 → 发送消息量=0。
4. 同一回合在 evening 时段处理时又会经“reply 在窗口内”再次产出事件（边界跨接既有多计语义），evening 报告里消息量正常 —— 唯独 day 报告出现“有回复、无消息”的自相矛盾。

结论：**配对口径（含边界跨接）与消息量口径（严格窗口）错配**。修复方向是让消息量认账“本报告已计为有效回复的消息”，而非收紧配对语义（后者改变既有 spec 行为与回合数，风险大）。

## Goals / Non-Goals

### Goals

1. 员工时效分布（独占/共享双轨）不再统计/展示未分配部门员工（`department_id` 为空者）。
2. 任一时段报告内，员工“回复量(群) ≥ 1 ⟹ 发送消息量 ≥ 1”口径自洽（跨窗边界回复计入消息量）。
3. 每月 1 号在日报任务结束后自动生成并推送上月月报：整月一整份、不分时段、纯统计栏目、数字与当月日报可对账。
4. 全部变更有对应 pytest / vitest 覆盖。

### Non-Goals

- 不改配对算法 `_in_slot` 的边界跨接语义与既有 spec `chat-analysis-evening-slot-window`。
- 不移除「员工群回复统计」模块的「未分配部门」分组与「未匹配回复人」治理表（全群口径治理用途，不在诉求内）。
- ~~不做前端报告页“月报”页签~~（2026-08-31 追加第 9 节已实现：顶部日报/月报 Tab，月报仅渲染纯统计栏目；月报时段不进入日报时段下拉，避免混用）。
- 不回填/修正历史已生成日报（重生成日报自动应用新口径）。
- 月报不做 LLM 栏目、不做夜间（night）槽合并（日报本身不含 night）。

## Decisions

### D1. 双轨过滤放在归责策略聚合层，字段保留恒空

`ExclusiveAttribution.aggregate`：`per_staff` 构建完成后，丢弃 `department_id is None` 的条目再进 `_group_by_department`；`unassigned_department_staffs` 键**保留但恒为 `[]`**（历史报告 JSON 兼容 + TS 类型最小变更）。`SharedAttribution._individual_contrib`：条目补 `department_id`（取该员工 answered 事件部门快照首个非空值），同样丢弃无部门员工。

附带效果（需在评审时向业务确认知晓）：独占轨“纯漏接”员工（只有 missed 事件、经 `assigned_staff_id` 建档，事件无部门快照）此前全部落在未分配组，本次将整体从双轨消失 —— 与“移除统计未分配部门员工的数据”的诉求一致。

- *备选*：用员工主数据实时回填部门 —— 否决：用户明确要求“移除”；且实时回填会让历史报告随主数据漂移，违背快照原则。

### D2. 消息量计数谓词 = 窗口 ∪ 本时段事件 reply_msgid 集合

`_compute_staff_message_counts` / `_compute_bound_staff_message_counts` 增加可选参数 `extra_reply_msgids: Optional[Set[str]]`：消息满足「窗口内」**或**「msgid ∈ extra_reply_msgids」即计数（sender_type=2 前提不变；绑定口径仍要求房间有 resolution 且发送者在 bound 集合 —— 边界跨接事件本就经过绑定过滤，天然满足）。`process_slot` 在步骤 4 用已产出的事件（`events` 列表）收集 `reply_msgid` 传入。四处消费（独占轨、共享轨、群回复统计、未匹配回复人）全部自洽。

- *备选 1*：收紧 `_in_slot` 为“仅 question 在窗口内” —— 否决：改变既有 spec 行为、日报回合数会变、上下游（超时清单/KPI）连锁抖动。
- *备选 2*：事件表冗余消息计数列 —— 否决：过度设计，窗口问题在计数侧修最直接。

### D3. 月报触发采用“日报任务末尾链式调用”，不注册独立 cron

`daily_chat_analysis_report` 完成主体逻辑后，若 `datetime.now(CST).day == 1` 则调用 `run_monthly_chat_analysis_report(ctx)`（`monthly_report_task.py` 暴露普通协程函数，**不用 `@task` 注册**，避免与链式调用双跑）。月报调用包裹独立 try/except：失败只记日志告警，不污染日报任务成败。上月最后一天的日报刚在链式前一秒完成 → 月报必然包含月末数据，严格满足“日报任务结束后执行”。

- *备选 1*：独立 `@task(day="1", hour="4")` —— 否决：日报含 LLM 分析、时长不定，固定时刻无法保证“日报之后”；月报若先跑会缺月末一天数据。
- *备选 2*：月报任务轮询等待月末日报 succeeded —— 否决：为罕见乱序引入轮询复杂度。
- 已知边界（接受）：若 1 号当天调度进程未运行（宕机/发布窗口），链式月报随之缺失；补救 = `python scripts/run_chat_analysis_monthly.py --month <YYYY-MM> --clear`；定时口径固定 clear_existing=True（生成前定向清除既有月报记录，仅 month 槽，不触碰当月日报），生成幂等。

### D4. 月报存储：复用报告表 `time_slot="month"`，不落事件流水

`report_date = 上月最后一天`（如 2026-09-01 生成 8 月月报 → report_date=2026-08-31），`scan_window` = 上月首日 00:00 ~ 末日 24:00。月报**不写** `chat_analysis_reply_events`（事件按日月槽已存在，月度只读聚合）。`source_fingerprint` 用「月内各 (date, slot) 事件 id 边界 + 计数」哈希占位（列非空约束）。

配套防误删：`ChatAnalysisReportRepository.clear_by_date` 的两条 DELETE 增加 `time_slot != 'month'` 条件 —— 否则任何对月末日期的日报重生成（clear_existing=True）都会连带删掉该月月报。幂等：月报重跑先按 (report_date, time_slot="month") 定向删除旧报告行再重建（新增 `delete_month_report` 类的窄口径方法，禁止复用 clear_by_date）。

- *备选*：独立月报表 —— 否决：六类 JSON 列完全复用，新表 + 迁移成本不值；String(16) 的 time_slot 装得下 "month"。

### D5. 月报口径与日报对应：事件并集聚合 + 消息量逐槽重放 + 核对告警

- **事件类指标**（一览图 KPI、客户咨询量 TOP、双轨时效的时长/回复量/超时/漏接、群回复统计的回复量）：对 `chat_analysis_reply_events` 做「report_date ∈ 上月 AND time_slot IN ('day','evening')」区间 SQL 聚合 —— 数学上等价于把当月各日报槽位数字求和（含边界跨接的既有多计语义），与日报严格可对账。不 join 报告状态：日报失败但事件已落库的日子也计入（其数据与补跑成功后一致）。
- **消息量**：按「日 × 槽」重放日报计数口径 —— 逐日加载 `list_completed_by_date`，逐槽重放 D2 修复后的谓词（窗口 ∪ 该 (date,slot) 事件的 reply_msgid 集），绑定口径逐槽调用 `map_roomid_to_bound_responders(db, rooms, slot)`（与日报同函数同时段参数），结果按 wx 求和。
- **对应性核对**：聚合完成后，把重放得到的各 wx 消息量与「当月日报存量 `staff_snapshot_json`/`group_reply_stats_json` 按 wx 求和」比对，不一致仅输出 warning 日志（暴露值班表月中变更等漂移，供运营解释差异）。
- **行为数据分析**：与日报同口径（日报本就用全日原始消息、不按槽窗口），月报把当月各日原始消息一次性喂 `_compute_behavior_analysis`。
- *备选*：直接对日报存量 JSON 做逐字段合并 —— 否决：均值/分位数不可加，仍需事件重算；且依赖每日 JSON 齐全、格式版本脆弱。重放 + 核对以单一算法为准、漂移可观测。

### D6. 月报推送复用分享通道，日报推送排除 month 槽

月报生成 succeeded 后（在月报任务内）：`REPORT_SHARE_AUTO_PUSH` 开启时 `create_or_reuse(月末日期.isoformat(), "month")` 签发链接，`send_markdown_to_configured` 推送月报 markdown（新增 `build_monthly_push_content`：标题「YYYY-MM 聊天记录分析月报」+ 链接）。`SLOT_LABELS["month"] = "月报（整月）"`（仅标签字典，不进 `TIME_SLOTS` 窗口表）；分享页 LLM 栏目月报为空 → 按既有“空模块整块省略”规则自动隐藏，超时会话清单月报无事件同样隐藏。`share_push_task` 的 `list_succeeded_by_date` 结果过滤掉 `time_slot == "month"`，避免 1 号 08:30 的日报推送夹带月报链接。

## Risks / Trade-offs

- **历史报告残留**：历史 `staff_snapshot_json` 仍含未分配部门数据 —— 渲染端（页面 + 分享 HTML）删除区块后不再可见；重生成则彻底清除。
- **独占轨纯漏接员工消失**（D1 附带效果）：这些人原本就只在未分配组；若业务后续想看，可另立“按员工主数据回填部门”的后续变更。
- **消息量跨槽双计**：边界跨接回复会计入相邻两槽各自的消息量（与事件双计语义一致，保证单报告内自洽 + 月报=日报之和）；单看“全月去重消息总数”应另建口径，本次不做。
- **月报消息量漂移**：月中值班绑定调整会使“当期日报”与“月末重放”对已过日子的绑定口径不同 —— 核对告警（D5）暴露，人工解释。
- **链式触发依赖日报任务进程**：1 号调度缺失则月报缺失（D3 已列补救路径）。
- **月报性能**：逐日加载当月原始消息（~31 天 × 群数）为纯内存统计，无 LLM、无外部调用，预计分钟级；月报单独 AsyncSession 由任务上下文提供。

## Migration Plan

1. 合并部署（scheduler 镜像随 CI 发布）。
2. 首次生效：2026-09-01 03:00 日报跑完 8/31 后链式生成 8 月月报并推送（开关开启时）。
3. 8/30 张志高异常行：对 8/30 执行日报重生成（既有 task-rerun/手动触发）即可消除“消息量=0”。
4. 无 DB 迁移；无配置新增（复用 `REPORT_SHARE_AUTO_PUSH`）。

## Open Questions

1. 需求原文“绑定组中二、员工时效分布（独占 / 共享双轨）移除统计未分配部门员工的数据”中“二”若指某个名为「中二」的绑定组（即只在该群范围内过滤），与当前“全量双轨过滤”的实现范围不同 —— 当前按全量实现（更简单且报表无按群过滤入口）；若确需按群过滤请反馈。
2. ~~月报是否需要前端页签~~ 已决策：实现顶部日报/月报 Tab（见任务 9），分享链接推送渠道保持不变。
3. 月报推送是否需要独立开关（当前复用 `REPORT_SHARE_AUTO_PUSH`）。
