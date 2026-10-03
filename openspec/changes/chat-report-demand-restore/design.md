# Design

## Context

工作区已实现 2026-09 报告改版（未上线、未提交）：需求分析清单（requirement）替代诉求内容分析（demand），demand 生成链路/端点/栏目被移除，`demand_analysis_json` 列与历史数据保留。git HEAD 中旧 `DEMAND_PROMPT`、`DemandItem` 契约（category 六类 + 证据反查回填 roomid/customer）完整可复用。用户 2026-09-26 指示恢复该栏目并增强：按组别（群绑定负责人所属部门）分组 + 组别/诉求分类筛选。

关键既有机制（复用，不重造）：

- 合批管线：`CustomerViewBatchResult` / `DayViewBatchResult`（`CHAT_ANALYSIS_MERGE_BATCHES`）单次调用合并输出多维度，共享 transcript 输入。
- 证据回填：`_backfill_source_names` 从 evidence_message_ids 反查 roomid/客户名（demand 项单来源 roomid，与 requirement 多来源 customers 不同）。
- requirement 载荷模式：`_build_requirement_payload` 生成时分组落库，端点直读 `requirement_analysis_json`。
- module-status：端点 `_ne()` 非空判定产生信号。

## Goals / Non-Goals

**Goals:**

- demand 维度恢复生成并与 requirement 并存，历史 demand 数据在新栏目重新可见、可按组别分组。
- 组别口径：`roomid → Room.owner_staff_id → Staff.department_id → Department.name`，查询时计算。
- 组别/诉求分类筛选在平台页与分享页同口径。

**Non-Goals:**

- 不迁移/回填历史 `demand_analysis_json`（存量格式即新格式，天然兼容）。
- 不改动需求分析清单栏目既有行为（分组、筛选、导出）。
- 不做关键字搜索（用户仅要求组别/诉求分类筛选，后续可加）。
- 月报不接入该栏目（LLM 栏目月报同口径排除）。

## Decisions

### D1: 查询时分组（而非生成时快照落库）

requirement 在生成时把分组结果写进 JSON 落库；demand 反其道，`demand_analysis_json` 只存原始结构（topics/demands/top_questions，与历史格式一致），分组在 `/chat-analysis/demand` 端点与分享 HTML 构建时计算。

- 理由：历史报告的 demand 项只有 roomid，没有负责人部门快照；生成时分组会让历史报告无法分组展示（违反 spec「历史报告可分组展示」）。查询时按**当前**负责人组织归属分组，口径统一且零迁移。
- 取舍：负责人换部门后，历史报告分组会随之变化——接受（组别是「当前谁负责」的运营视角，非历史考古视角）。

### D2: 分组逻辑抽为共享纯函数

新增 `group_demands_by_owner_department(demands, room_dept_map)` 纯函数（放 service 层），输入扁平诉求项列表与 `roomid → 部门名` 映射，输出 `{groups: [{group_name, items}], summary}`。三个消费方复用：查询端点、导出（module=demand）、分享 HTML 数据组装。映射批量构建：收集 roomid → 一次查询 Room（owner_staff_id）→ 一次查询 Staff（department_id）→ 一次查询 Department（name），未绑定/无部门/roomid 缺失归「未绑定」置底，部门组按部门表顺序排列。

- 备选：三处各写一遍 → 拒绝（口径漂移风险）。

### D3: LLM 恢复走合批，不新增调用

`DEMAND_PROMPT` 从 git HEAD 恢复，并回客户视角批（`CustomerViewBatchResult` 加 `demand` 字段；`DayViewBatchResult` 同步）。transcript 输入不变（合批复用），仅增加输出 token（demands ≤15 项、topics ≤8、top_questions ≤8，沿用旧上限），对日成本影响 <5%（生产基线见记忆 55.8 元/日）。证据过滤、意图预过滤、降级语义全部走既有机制；demand 批内失败不阻塞 requirement（同批隔离，沿用现有 per-dimension try 语义）。

### D4: 栏目序次与信号

导航十栏：诉求内容分析插在「需求分析清单」之后（业务序号顺延重编）。module-status 恢复 `demand` 信号（`_ne(demand_analysis_json)`）。导出 module 集合加 `demand`，列：组别、诉求分类（中文）、诉求标题、说明、来源客户（客户名/群名），应用筛选。

### D5: 前端镜像 RequirementSection 模式

新增 `DemandSection.vue`（组块 + 组标题 + 分类标签 + 明细行 + 摘要卡），筛选接入 `useSectionFilters`（组别 chips + 分类 chips + 计数 + 组块整体隐藏逻辑与需求清单一致）；api 模块加 `DemandItem/DemandGroup/DemandData` 类型与 `getDemand()`。分享 HTML 渲染器加同构区块与原生 JS 筛选（数据在分享生成时已含分组结果，页面内筛选零请求）。

## Risks / Trade-offs

- [工作区有大量未提交改版变更，同文件并行修改冲突] → 实施前先与用户确认将现有改版提交或至少 stash 基线；本变更在其上叠加，避免混入无关 diff。
- [恢复 demand 增加日 LLM 成本] → 合批复用 transcript，仅增量输出 token；沿用条目上限；上线后观察 usage 记录（既有 llm-usage 观测）。
- [组别依赖现势组织数据，负责人未绑定的群集中时「未绑定」组过大] → 端点在 summary 附未绑定计数，前端组块标题明示；推动群绑定维护属运营动作，不在本变更内。
- [历史 demand 项 evidence 反查格式差异（旧数据已回填 roomid）] → 分组只用 roomid 字段，不触碰 evidence；单测覆盖历史样例数据。

## Migration Plan

1. 后端先合入（生成链路 + 端点 + 导出 + 分享渲染），历史报告立即恢复可见。
2. 无 DB 迁移；`demand_analysis_json` 列复用，列注释由「已停用」改回。
3. 回滚 = revert 单次合入，列与数据不受影响。

## Open Questions

- 栏目序次暂定「需求分析清单」之后，上线前用户可调整（纯前端常量）。
- 「未绑定」组文案与是否需要警示样式，实现时按现有空态样式定。
