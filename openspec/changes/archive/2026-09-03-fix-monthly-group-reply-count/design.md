# Design: fix-monthly-group-reply-count

## Context

群回复统计聚合位于 `ChatAnalysisReportService._aggregate_group_reply_stats`（`backend/app/services/chat_analysis_report.py`），核心逻辑：按回复人企微id聚合事件，`replied_room_count = len(去重 roomid 集合)`。

- 日报（`process_slot`）：传入单槽事件，"该时段回复过的去重群数"，口径合理，**保持不变**。
- 月报（`ChatAnalysisMonthlyService.process_month`）：把**整月 day+evening 事件并集**直接传入同一函数，得到"整月去重群数"——同一群 30 天只记 1，即本次要修复的问题。

事件以 `AttributionEvent`（dataclass，`backend/app/services/attribution_strategy.py`）为载体，当前不含 `report_date`，因此聚合函数无法区分"同群不同日"。

月报编排中 `_check_daily_correspondence` 仅核对 `message_count`（消息量），不核对 `replied_room_count`，本变更不影响该核对逻辑。

## Goals / Non-Goals

**Goals**

1. 月报中全部「回复量」统计（员工群回复统计、员工时效独占/共享/未匹配各表）= 群·日数：`Σ(每个自然日的去重回复群数)`，月报内口径统一。
2. 日报口径、`message_count`、部门快照、姓名兜底、排序规则全部不变。
3. 聚合逻辑单点维护：月报与日报共用同一实现，仅口径参数不同。
4. 展示层（报告页 + 分享 HTML）在月报语境明确标注新口径，消除歧义。

**Non-Goals**

- 不改日报的"回复量(群)"定义。
- 不迁移/改写历史月报存量 JSON（靠重跑刷新）。
- 不改动消息量重放、超时清单、KPI 等其他月报栏目。

## Decisions

### D1: 口径粒度取「自然日 × 群」，而非「日槽 × 群」

用户示例："1 号在 A 群回复、2 号也在 A 群回复 → 记 2"；"30 天在一个群活跃 → 应该是 30"。

- 按**自然日**去重：同一天 day/evening 两槽命中同一群记 1，30 天持续活跃记 30，与用户期望一致。
- 按「日槽」去重会得到 60（每天早晚都在同群回复时），与用户明确给出的期望值 30 矛盾。

**Alternative considered**：按日槽去重——优点是与"日报数字直加"严格可加和；缺点是与用户期望不符，且月报本就存在"绑定月中变更导致与日报直加不一致需容忍"的先例（`_check_daily_correspondence` 仅告警不阻断），可加和性非硬约束。故弃用。

### D2: 实现方式 = `AttributionEvent` 补 `report_date` + 聚合函数加 `distinct_by_day` 参数

- `AttributionEvent` 追加 `report_date: Optional[date] = None`（dataclass 尾部带默认值，既有构造点不受影响）。
- `_aggregate_group_reply_stats(..., distinct_by_day: bool = False)`：`False`（默认，日报）去重键为 `e.roomid`；`True`（月报）去重键为 `(e.report_date, e.roomid)`。
- 月报 `_project_attribution_events` 投影时补 `report_date=e.report_date`；调用处传 `distinct_by_day=True`。
- 日报 `process_slot` 构造 `AttributionEvent` 时同样补 `report_date=e.report_date`（字段语义完整，便于后续复用）。

**Alternative considered**：月报服务另写一套月度聚合（复制姓名兜底/部门映射/排序）——重复逻辑、口径易漂移，弃用；给聚合函数注入"去重键函数"参数——过度抽象，布尔参数足够，弃用。

### D3: 展示层按报告模式切换列标题

- 报告页（`ChatAnalysisView.vue`）：`groupReplyColumns` 由静态常量改为 computed——日报「回复量(群)」，月报「回复量(群·日)」并加 tooltip："每个自然日每个群记 1 次，整月累加"。
- 分享 HTML（`chat_report_share_html.py`）：`slot == month` 时群回复统计表头用「回复量(群·日)」，区块附口径注记；日报不变。

### D4: 历史月报不迁移，重跑刷新

历史月报 JSON 中的 `replied_room_count` 为旧口径。通过既有受控入口重跑：

```bash
cd backend && python scripts/run_chat_analysis_monthly.py --month 2026-08 --clear
```

（`--clear` 仅定向删除 month 槽后重建，不触碰当月日报。）

### D5: 排序与接口契约不变

`replied_room_count` 字段名、类型（int）、排序规则（按回复量降序、同量按企微id字典序）、接口返回结构均不变——仅数值口径变化，前端/分享页无需适配数据结构。

### D6: 范围扩展至员工时效双轨与未匹配表（实施中经用户确认统一）

实施中发现月报「员工时效分布」独占/共享/未匹配各表的回复量同样是整月去重群数（`attribution_strategy.py` 聚合）。若只改群回复统计栏，同一份月报内两套口径并存。经用户确认**统一改为群·日**：

- `AttributionStrategy.aggregate` 抽象接口与独占/共享实现、`_individual_contrib`、`_aggregate_unmatched`、`_aggregate_staff_timeliness`、`_aggregate_group_reply_stats` 统一加 `distinct_by_day: bool = False` 参数，去重键 `(e.report_date, e.roomid)`。
- 月报编排两处聚合调用均传 `distinct_by_day=True`；日报默认 False 行为不变。
- 展示层四处回复量列标题随报告模式切换「回复量(群·日)」；分享 HTML 渲染注册表全部 renderer 统一加 `monthly` 参数（默认 False，仅 staff/group_reply 使用），context 由分享服务注入 `monthly: time_slot == MONTH_SLOT`。

**Alternative considered**：仅改「员工群回复统计」栏（原提案范围）——月报内口径不一致，弃用。

### D7: 分享渲染版本 bump

月报分享 HTML 有基于 `_RENDER_VERSION` 的缓存复用（版本一致则复用已签发链接的渲染产物）。表头与口径注记变化后 bump 至 5，保证既有月报分享链接按新口径重渲染。

## Risks / Trade-offs

- **月报群回复量不再等于各日报直加**：同日 day+evening 同群在月报只计 1 次。已在需求侧确认（用户期望 30 而非 60），并在 spec 与列标题口径标注中显式说明，避免运营对账困惑。
- **`AttributionEvent` 增字段**：dataclass 尾部默认值字段，所有既有构造点（关键字传参）无需改动，无破坏性。
- **历史月报数字与列标题短暂不一致**：重跑前的旧月报在新标题下展示旧口径数字。缓解：发布后立即重跑历史月份；期间差异由口径注记解释。

## Migration Plan

1. 后端聚合口径与展示标注改造完成、测试全绿后合入。
2. 对已生成的历史月份逐一执行 `python scripts/run_chat_analysis_monthly.py --month YYYY-MM --clear` 刷新（当前仅 2026-08 有月报存量）。
3. 重跑后抽查月报「员工群回复统计」：单群持续活跃员工的回复量应接近其活跃天数。

## Open Questions

- 无（口径粒度已由需求方示例明确为自然日）。
