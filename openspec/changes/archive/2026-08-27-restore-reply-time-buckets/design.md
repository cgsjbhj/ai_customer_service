## Context

- 279e316（8/14 报告补充）将员工时效改为双轨归责（独占/共享）时，把 `aggregate_overview` 中的 buckets group-by 一并移除，但 `_build_markdown` 的分桶表渲染代码（`_BUCKET_LABELS` / `_BUCKET_ORDER_MD`）保留 → KPI 分桶表全 0
- 事件表 `chat_analysis_reply_events.bucket` 列始终在写入（配对算法产出 `under_1/1_5/5_15/15_30/over_30/unanswered`），恢复聚合零迁移成本
- 员工时效双轨只有 avg/median/P90/超时率汇总，缺少分布形态
- 定时任务已有 `CHAT_ANALYSIS_LLM_ENABLED` → `skip_llm` 接线（8/18 hotfix），只差默认值

## Goals / Non-Goals

**Goals:**

- 一览图 KPI（API + 前端 + Markdown）恢复总回合分桶分布
- 每个绑定员工（独占轨 + 共享轨首响）获得 0-5/5-10/10-15/15-30/30+ 分钟细分分桶，Markdown 另起一栏、前端表格加列
- 定时任务默认不再请求大模型（skip_llm 模式），代码能力保留可随时开启

**Non-Goals:**

- 不改粗分桶口径（`under_1/1_5/...` 与配对算法 `_bucket_of` 保持不动），细分分桶仅用于员工级展示
- 不改配对算法、归责语义、绑定组解析
- 不删 LLM 分析代码（skip_llm 参数与开关接线已存在）

## Decisions

### D1：细分分桶在归责层算，不复用事件表 bucket 列

事件表 bucket 是 6 桶粗口径（边界 <60/<300/<900/<1800），用户要的是 5 桶细口径（<300/<600/<900/<1800）。在 `attribution_strategy` 内对已收集的 `durations` 列表 `_bucketize`，不落库不加列 —— 分桶是聚合期视图，JSON 快照（`staff_snapshot_json`）已足够持久化。

### D2：边界归上界

300s 归 `5_10`（非 `under_5`），与"5-10 分钟"字面语义一致；粗分桶归下界的口径不动（两套口径并存，各自标注清楚）。

### D3：Markdown 另起一栏放在 KPI 之后

「二、绑定员工回复时间细分」紧跟一览图（KPI 分桶是全局口径、员工分桶是个人口径，相邻呈现便于对比），原二~六章顺延为三~七。

### D4：LLM 开关改默认值而非删代码

`CHAT_ANALYSIS_LLM_ENABLED: bool = False` + `.env.example=false`；部署层注入 `true` 即恢复三维分析。避免删代码后在需要时无法快速恢复（与 8/18 hotfix 的设计意图一致）。

## Risks / Trade-offs

- 老报告（本次上线前生成）`staff_snapshot_json` 无 `reply_time_buckets` 键 → 前端 `Partial` 类型 + `?? 0`、后端 `.get(k, 0)` 均容忍缺省；Markdown 仅重生成时更新
- 员工时效表格加 5 列后变宽 → 列宽 80 紧凑 + 表头 hover 提示说明口径
- LLM 默认关闭后新报告的诉求/服务/产品三维度为空 → 与「报告优化」方向一致（管理层当前只看时效），module-status 前端已有空态兜底

## Open Questions

（无）
