## Context

见 proposal.md「Why」——9/14 GuanMaiKeFu3「回复群 34 / 消息数 0」的根因是 `_aggregate_group_reply_stats` 的去重群数用整天 `groups_raw`（无槽位窗口过滤），而 `_compute_staff_message_counts` 的发送消息总数按槽位窗口（+配对跨窗补计）。两者输入消息集不同，导致不变式「回复群 ≥1 ⟹ 消息数 ≥1」可被打破。

现状约束：
- `process_slot` 按 (report_date, time_slot) 生成并持久化 `group_reply_stats_json`，读取端 `get_group_reply_stats` 直接透传，无重算；
- 月报（`chat_analysis_monthly.py`）用整月 `month_groups` + `distinct_by_day=True` 聚合，计数由 `_replay_month_message_counts` 逐日逐槽重放，月报口径本身自洽；
- 原始消息唯一持久层是 `ChatRecordDay.messages_json`（按 群×日 存），报告生成与本次明细下钻共用该数据源；
- 消息过滤管线为 `normalize_messages → _drop_notice_messages → _dedup_bursts`（`_build_groups_raw`）。

## Goals / Non-Goals

**Goals:**
- 日报三槽的回复量（群）与发送消息总数基于同一消息集（同窗口 + 同跨窗补计），不变式成立；
- 提供与统计同口径的行级消息明细查询（后端接口 + 前端小窗），支撑人工复核与异常定位；
- 月报行为、既有查询接口契约、历史报告数据兼容性均不变。

**Non-Goals:**
- 不回填历史报告的 `group_reply_stats_json`（需要时用既有 task-rerun 重跑槽位刷新）；
- 不做未匹配回复人表 / 员工时效模块的明细下钻、月报明细、分享页明细入口；
- 不引入虚拟滚动（单员工单日消息量级为数百条，普通滚动列表足够）。

## Decisions

### D1 口径修复：给聚合方法加窗口参数，而非改计数口径

`_aggregate_group_reply_stats(messages_groups, message_count_by_wx, distinct_by_day=False)` 增加可选参数 `slot_start_ms: Optional[int]`、`slot_end_ms: Optional[int]`、`extra_reply_msgids: Optional[Set[str]]`：

- 日报调用点（`process_slot`）：传 `_slot_window_ms(report_date, time_slot)` 与 `reply_msgids`（与 `:1109` 计数同源同集）；
- 月报调用点（`chat_analysis_monthly.py:156`）：不传（None），保持整月群·日口径，行为零变化；
- 过滤谓词与 `_compute_staff_message_counts` 完全一致：`sender_type=2` 且（窗口内 OR msgid ∈ extra_reply_msgids），从同一份 `groups_raw` 聚合。

**备选否决**：
- 把发送消息总数改成整天口径对齐回复量——违反既有 spec「发送消息总数统计：报告时段窗口内」的语义，且前端模块按槽切换展示，整天口径让三槽数字雷同、失去意义；
- 持久化一份"日级整天口径"统计供三槽共用——新增存储与 API 语义变更，历史数据不兼容，收益低。

同时提取共用过滤函数（如 `_iter_staff_slot_messages(groups, start, end, extra_msgids)`，yield 归一化消息），`_compute_staff_message_counts`、`_aggregate_group_reply_stats`、明细查询三处共用，从代码结构上保证口径不再漂移。

### D2 明细查询：view-time 重放，不落库

新增 service 方法（如 `list_staff_reply_messages(report_date, time_slot, wx_user_id)`）：

1. `_load_group_records(report_date)` → `_build_groups_raw(records)`（与生成时完全相同的过滤管线）；
2. 过滤 `from_user == wx_user_id` 且 `sender_type=2` 的全部消息（**不**按窗口过滤，全部返回并打标）；
3. 每条计算：`slot`（按 msgtime 上海时区映射 day/evening/night；报告日之外或 msgtime≤0 标 `unknown`）、`counted`（窗口内 OR msgid ∈ extra_reply_msgids）；
4. `extra_reply_msgids` 取自 `repository.list_slot_events(report_date, time_slot)` 的 `reply_msgid` 集合（与生成时 `:1109` 同源）；
5. 按 msgtime 升序返回。

**备选否决**：生成时把明细落库（新表/新 JSON 字段）——存储膨胀、生成链路改动大，且重放天然与 ChatRecordDay 数据一致；单员工单日重放为纯内存毫秒级操作，无性能问题。

**Trade-off**：当日记录后续被补采更新时，明细与报告生成时刻的数字可能微小漂移——复核场景下这是特性（暴露数据更新）而非缺陷；明细页文案注明"按当前采集数据重放"。

### D3 API 契约

`POST /chat-analysis/group-reply-stats/messages`（与既有 `/chat-analysis/group-reply-stats` 同前缀族；POST-only 红线；api_router 全局登录鉴权）：

- Request: `{report_date: str(YYYY-MM-DD), time_slot: str, responder_wx_user_id: str}`（复用既有 `ReportDateRequest` 校验模式 + 新增字段）；
- Response `data`: `{items: [{msgid, roomid, room_name, msgtime(ms), slot, counted, content_preview}], total}`；`content_preview` 截断 64 字符；
- `time_slot=month` 或报告/记录不存在 → `items=[]`（空态而非报错，与既有查询接口语义一致）。

### D4 前端小窗

- `ChatAnalysisView.vue` 员工群回复统计各分表加操作列「消息」按钮 → `NModal`（title=`{员工名} · {时段标签}消息明细`）；
- 列表：`max-height + overflow-y` 的普通滚动列表，行字段 发生时间（`YYYY-MM-DD HH:mm:ss`）、群名、所属时段、计入状态（NTag：计入=success / 未计入=default / unknown=warning）、内容预览；
- 复用页面既有的请求 loading/error 处理模式；打开时按当前 date+slot 拉取，切换时段后重新打开自然刷新；
- `src/api/modules/chat-analysis-report.ts` 新增 `fetchGroupReplyMessages()` 封装。

### D5 月报对应性核对不受影响

`_check_daily_correspondence` 与月报 replay 核对只覆盖**消息量**（message_count），本次修复不改消息量口径；回复量不参与 daily→monthly 核对。任务中保留一步验证（跑月报对应性单测确认无回归）。

## Risks / Trade-offs

- **[Risk] 历史报告仍显示不一致数字（回复群整天口径）** → 缓解：spec 已有历史数据兼容渲染；运营需要修正某日数字时用 task-rerun 重跑该槽位即可；
- **[Risk] 回复量改为槽内口径后数字变小，运营疑问"为什么降了"** → 缓解：三槽切换互补可见；月报群·日口径（月度汇总视角）不变；发布说明中说明口径修正动机（本变更提案即记录）；
- **[Risk] msgtime 异常（0 / 秒级 / 跨日）消息三个槽都不计入** → 缓解：明细页 `slot=unknown + counted=false` 直接暴露异常数据，可据此定位采集侧问题（GuanMaiKeFu3 若三槽全 0 即属此类，用明细页一步定位）；
- **[Risk] 三处共用过滤器重构引入计数回归** → 缓解：`_compute_staff_message_counts` / `_aggregate_group_reply_stats` 既有单测先跑（改动前基线），重构后全量通过再合入。

## Migration Plan

1. 后端口径修复 + 明细接口上线（历史报告不动）；
2. 前端小窗上线；
3. 若需修正 9/14 等历史日期：用 task-rerun 重跑对应日期三槽报告（既有能力，无新开发）；
4. 回滚：纯代码回滚即可，无数据迁移；回滚后历史报告数据不受影响（本次不写任何旧数据）。
