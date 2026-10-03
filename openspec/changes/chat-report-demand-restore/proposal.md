# Proposal

## Why

2026-09 报告改版将「诉求内容分析」(demand) 栏目以「需求分析清单」(requirement) 替代并移除生成链路（工作区未上线变更）。用户 2026-09-26 明确指示：报告**仍需要诉求内容分析**视角——需求清单是「可排期改进」提炼，诉求内容分析是客户原始诉求的分类盘点，二者定位不同不可互替；且该栏目需增强为**按组别（群绑定负责人所属部门）聚类展示**并支持**组别/诉求分类筛选**，便于按负责团队定位与跟进客户诉求。

## What Changes

- **恢复 demand 生成链路**：客户视角 LLM 合批重新输出诉求内容分析（topics/demands 结构复用既有 `DemandItem` 契约，含 category 诉求分类），写入既有 `demand_analysis_json` 列（列已保留，无需迁移）；module-status 恢复 demand 信号。
- **修订替代条款**：`chat-report-requirement-list` 中「需求清单替代诉求内容分析（BREAKING 移除）」改为**两栏目并存**——需求分析清单保留，诉求内容分析恢复为独立栏目；历史报告 demand 数据重新可见。
- **按组别分组展示**：`POST /chat-analysis/demand` 查询端点返回时按**组别 = 群绑定负责人（Room.owner）所属部门**分组（组块 + 组内诉求明细 + 统计摘要）；未绑定负责人的群归「未绑定」组置底；分组由服务端查询时计算（roomid → 负责人 → 部门现势快照），历史报告数据同样可分组展示。
- **新增筛选**：诉求内容分析栏目客户端筛选——组别筛选（全部 + 各组 + 未绑定）与诉求分类筛选（全部 + 出现过的分类），实时结果计数，筛选状态栏目间保留/报告切换清空。
- **导航/分享/导出接入**：平台页左侧导航新增「诉求内容分析」栏目（位于需求分析清单之后，九栏变十栏）；分享页按同口径渲染该栏目与筛选（免登录 CSV 导出）；导出端点支持 `module=demand`（xlsx 含组别、分类、标题、明细、来源客户列，应用筛选）。

## Capabilities

### New Capabilities

- `chat-report-demand-analysis`: 诉求内容分析栏目（恢复）——LLM 生成契约、按负责人所属组别（部门）分组展示与统计摘要、查询端点、组别/诉求分类筛选、空态与降级语义。

### Modified Capabilities

- `chat-report-requirement-list`: 「需求清单生成替代诉求内容分析」BREAKING 条款修订为两栏目并存；demand 生成与查询端点恢复、module-status 恢复 demand 信号。
- `chat-report-section-filters`: 新增诉求内容分析栏目的组别/诉求分类客户端筛选要求。
- `chat-report-leftnav-layout`: 日报栏目清单从九栏扩为十栏（新增诉求内容分析，序次在需求分析清单之后）。
- `chat-report-section-export`: 导出 module 集合新增 `demand` 及其导出列口径。
- `chat-report-share`: 分享页模块从九大改十大，含诉求内容分析栏目与同等筛选/导出。

## Impact

- **后端**：`app/agents/chat_analysis_report/`（schemas/prompts 恢复 demand 输出并并入合批）、`app/services/chat_analysis_report.py`（demand payload 构建、查询时组别分组）、`app/api/endpoints/chat_analysis_report.py`（恢复 `/chat-analysis/demand` 端点、module-status 信号）、`app/services/chat_analysis_export.py`（demand 导出）、`app/services/chat_report_share_html.py`/`chat_report_share_service.py`（分享页栏目）。
- **前端**：`views/chat-analysis/sections/DemandSection.vue`（新增）、导航注册、`useSectionFilters` 扩展、api 模块类型与请求。
- **数据**：无迁移——`demand_analysis_json` 列与历史数据保留，直接复用。
- **测试**：后端 pytest（端点/服务/payload 分组）、前端 vitest（新 section、筛选）。
- **月报**：demand 属 LLM 栏目，月报不含该栏目（与需求清单同口径）。
