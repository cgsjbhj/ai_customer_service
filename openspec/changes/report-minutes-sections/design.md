# Design

## Context

- 归档顺序依赖：`chat-report-share` 的「静态报告页内容与样式」requirement 同时被在途 change `fix-report-share-feedback` 修改（导出全量跨分页语义），本 change 的该 delta 基于叠加后文本编写，**归档须在其后**。
- 报告栏目接入点（探索结论）：`process_slot` L1356-1377 写回 JSON 列；date 级 LLM 先例 `_prepare_date_llm_context`（一次计算、三槽复用、`_invoke_json` json_mode 管道 + usage_tracker 记账）；分享页 `_SECTION_RENDERERS` 注册表与 `_RENDER_VERSION=8`（test 硬断言）；导出 `MODULE_TITLES`/builders；月报三处。
- 用户需求修正（2026-11-04）：① 展示形态直接参考 WorkBuddy「CSM 日报」原型（`prototype-workbuddy.png`，本目录）：指标卡 + 提交情况汇总条 + 纪要卡片流（每条一卡 + 五段式点评：问题/方案、当日工作、老板视角、异常、提示 + 折叠原文）；② 五段点评为 LLM 生成，token 消耗预期内；③ 纪要来源当前=群聊记录，后续接入其他平台（部分信息不在客户群发），须保留来源扩展性。原型中的"外勤打卡表"（纷享销客 CRM 来源）当前无数据源，不在本期范围。

## Goals / Non-Goals

**Goals:** 来源抽象的纪要识别（首版群聊）→ 分节解析 → date 级 LLM 五段点评 → 四出口展示（指标卡/汇总条/卡片流）；实施组独立实体；纪要不污染配对与其他 LLM 栏目。

**Non-Goals:** 外勤打卡表与其他平台数据源接入（仅留 source 抽象位）；纪要编辑/修订；点评的多轮交互优化；月报点评。

## Decisions

### D1 实施组：新实体（不变，见前一版）

新表 `implementation_groups` + `implementation_group_members`（多对多，仿 BindingGroupMember），配套 repo/service/endpoint（`/implementation-groups/*`）+ 路由注册 + alembic + `models/__init__.py` 导入。不复用 Department。

### D2 来源适配层 + 解析器

- `app/services/minutes_source.py`：来源适配接口——按报告窗口产出规范化"纪要原始条目"（发送人 wx、发送人名、正文、msgtime、群名、msgid、source）。首版实现 `wecom_group`：扫窗口内全部群消息（复用 `_load_group_records` 产物，零额外查询），标记前缀匹配（NFKC+strip 后 `【#+(实施|回访)纪要#+】`，行首），发送人 ∈ 实施组并集；同人同日同正文合并计 1 条并标 `dedup: true`。后续数据源（如 CRM）实现同接口即可接入，栏目渲染按 `source` 分流。
- `app/services/minutes_parser.py`（纯函数）：四节切分（宽容节名、缺失空串、失败兜底原文入"今日工作"），逐字摘录。

### D3 LLM 五段式点评：date 级批量、复用 `_invoke_json` 管道

- schema（`agents/chat_analysis_report/schemas.py` 新增）：`MinutesCommentResult{items: [{msgid, problem_solution, today_work, boss_view, anomaly, tip}]}`，json_mode 输出。
- prompt（`prompts.py` 新增）：输入当日全部条目（msgid + 类型 + 四节原文），要求对每条产出五段（问题/方案、当日工作、老板视角、异常、提示），每段 ≤120 字、事实取材原文不得编造。
- 调用位置：`_prepare_date_llm_context` 同层的 date 级步骤（在 `process_date` 中、`_build_events` 之前），一次调用产出全日点评，三槽共享（纪要不按时段切分——条目归属到"当日"而非槽，分钟栏目在 day 槽承载当日全部条目，evening/night 槽的 minutes 为空？**否**——纪要是"当日"粒度，日报三槽只在 day 槽渲染 minutes（evening/night 的 module-status 为无数据），避免同日条目在三槽重复。月报=整月条目。
- 失败降级：单次调用异常 → 全部条目无点评 + 告警日志，报告照常 succeeded（与现有维度分析降级语义一致）；费用经 usage_tracker 记账。

### D4 栏目数据结构与接入

`minutes_json` payload（day 槽承载）：
`{stats: {impl_count, visit_count, member_count, zero_submission_members: [{group_name, staff_name}]}, groups: [{group_id, group_name, members: [{staff_name, wx_user_id, items: [{type, source, base_info, today_work, issues, tomorrow_plan, comment?: {problem_solution, today_work, boss_view, anomaly, tip}, room_name, msgtime, dedup}]}]}]}`

后端接入清单：模型加列 + 迁移 → `_compute_minutes`（来源适配 + 解析 + 点评合并 + 组块/统计）+ process_slot 写回（day 槽）→ schemas/module-status/EXPORT_MODULES（minutes 仅日报展示 + 月报子集）→ 端点 `POST /chat-analysis/minutes` → share context + `_RENDER_VERSION` 8→9（硬断言测试同步）→ `_section_minutes` 渲染（指标卡 + 蓝底汇总条 + 卡片流 + `<details>` 折叠原文）+ 注册表末位 → export `_build_minutes_sheet`（扁平表 + 点评合并列）→ 月报 `process_month` 整月条目（无点评）。evening/night 槽 minutes_json 置空（module-status 无数据）。

### D5 统计口径保护

纪要 msgid 并入配对排除集（`exclude_msgids`）与 LLM 维度输入过滤；消息量/群回复统计不过滤。

### D6 前端

- `MinutesSection.vue`：指标卡行（n-statistic×4）+ 蓝底汇总条（零纪要成员标签）+ 卡片流（自定义卡片：类型 NTag + 姓名（组）+ 基本信息要点 + 五段点评分块 + NCollapse 原文）；`ChatAnalysisView`/`useSectionState`/api 接入同前。
- 实施组管理页同前（CRUD + 成员多选）。

## Risks / Trade-offs

- [LLM 点评费用与质量] → date 级一次批量调用、每段限长、prompt 约束"取材原文"；deepseek-v4-flash 单价低，日成本 ≈ 条数×短文本一次调用，预期内；失败降级不影响报告。
- [纪要为"当日"粒度与三槽模型不匹配] → 明确 day 槽承载、evening/night 置空；月报整月窗口。
- [同人多组重复展示] → 沿用"各组各一份"语义。
- [未来数据源字段差异（如 CRM 无群名、有打卡时长）] → source 抽象以"规范化原始条目"为契约，新源自带字段映射；payload 已带 source 字段，渲染按 source 分流预留。
- [`_RENDER_VERSION` 递增] → 沿用既有规则（重生成重建），硬断言测试同步。
- [超长原文撑爆卡片/HTML] → 卡片折叠原文；分享页 `_esc` 转义；xlsx 单元格上限远超纪要体量。

## Migration Plan

两个 alembic 迁移（新表 + report 加列），纯增量。部署后历史报告无纪要栏；按需对近期日期重跑（`scripts/run_chat_analysis_report.py -st -ed`，会调 LLM 点评——token 预期内）。回滚 = 回滚代码。
