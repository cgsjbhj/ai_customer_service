# Proposal: fix-monthly-group-reply-count

## Why

月报「员工群回复统计」栏的回复量（`replied_room_count`）当前沿用日报聚合实现：对**整月全部事件**做全局去重群数。这导致同一群即使整月每天都有人工回复，也只记 1：

- 1 号在 A 群回复、2 号也在 A 群回复 → 现在记 1，业务期望记 2；
- 员工 30 天持续在同一个群活跃 → 现在记 1，业务期望记 30。

月报语境下"整月去重群数"衡量的是覆盖广度，无法反映持续服务的活跃程度，统计口径不合理。

## What Changes

- 月报中全部「回复量」统计改为**群·日口径**：每个自然日内每个去重群记 1，整月累加（同一天 day/evening 两槽命中同一群只记 1；不同天同群分别累计）。覆盖四处（实施中经用户确认从单栏扩展为统一口径）：
  - 三、员工群回复统计（全群口径）
  - 二、员工时效分布-独占组表
  - 二、员工时效分布-共享组个人首响贡献表
  - 二、员工时效分布-未匹配回复人表
- 日报口径**不变**（时段内去重群数，语义依旧合理）。
- 聚合实现参数化复用既有函数（`_aggregate_group_reply_stats`、归责策略 `aggregate`、`_individual_contrib`、`_aggregate_unmatched` 均加 `distinct_by_day` 参数），姓名兜底、部门快照、排序逻辑不变，不复制代码。
- 展示层同步口径标注：报告页月报视图与分享静态 HTML 中回复量列标题在月报语境显示为「回复量(群·日)」并附口径说明（「每个自然日每个群记 1 次，整月累加」），日报保持「回复量(群)」。
- 分享渲染版本号 bump 至 v5，使既有月报分享缓存按新口径重渲染。
- 历史已生成月报不迁移存储，通过既有手动脚本 `--clear` 重跑刷新。

## Capabilities

### Modified

- `staff-group-reply-stats`：全群口径回复量聚合增加月报「群·日」口径分支（日报口径保持不变）。
- `staff-timeliness-reporting`：「回复量为去重群数」增加月报群·日口径例外（独占/共享/未匹配各表统一）。
- `chat-analysis-monthly-report`：月报数据对应关系明确群回复统计的群·日口径及其与日报直加的差异性。

### New

- 无。

### Removed

- 无。

## Impact

- **后端**（`/backend`）：
  - `app/services/attribution_strategy.py`：`AttributionEvent` 追加 `report_date` 字段（带默认值，向后兼容）；策略 `aggregate` / `_individual_contrib` 加 `distinct_by_day` 参数。
  - `app/services/chat_analysis_report.py`：`_aggregate_group_reply_stats`、`_aggregate_staff_timeliness`、`_aggregate_unmatched` 增加 `distinct_by_day` 参数；日报构造 `AttributionEvent` 时补 `report_date`。
  - `app/services/chat_analysis_monthly.py`：事件投影补 `report_date`，两处聚合调用传 `distinct_by_day=True`。
  - `app/services/chat_report_share_html.py`：表头常量改为按口径生成的函数，渲染函数统一加 `monthly` 参数，月报附口径注记。
  - `app/services/chat_report_share_service.py`：分享 context 增加 `monthly` 标志；`_RENDER_VERSION` bump 至 5。
- **前端**（`/frontend`）：`ChatAnalysisView.vue` 四处回复量列标题按日报/月报模式区分（computed 化），员工时效与群回复统计区块在月报加口径注记。
- **测试**：后端单测（聚合口径、月报编排、分享 HTML）、前端既有测试需回归。
- **数据**：历史月报数字为旧口径，需重跑刷新（运维步骤，见 tasks）。
