# Design

## Context

- 平台报告页为单文件 `frontend/src/views/chat-analysis/ChatAnalysisView.vue`（974 行）：顶部筛选卡 + `n-collapse` 纵向九栏平铺，懒加载由 `/chat-analysis/module-status` 门控。
- 分享页由 `backend/app/services/chat_report_share_html.py`（968 行纯渲染器）生成自包含静态 HTML 上传 COS，`_RENDER_VERSION=6`；栏目注册表 `_SECTION_RENDERERS` 复刻平台九栏。
- LLM 三维分析（demand/service/product）在 `backend/app/agents/chat_analysis_report/` 产出，`demand_analysis_json` 落库；报告生成管线见 `app/services/chat_analysis_report.py`。
- 既有导出范式：后端 openpyxl 生成 xlsx → `{filename, content_base64}` → 前端 base64 转 Blob 下载（`chat_analysis_export.py` 超时清单导出）。
- 部门（AI组/交付组/售后技术支持组/ka组）已建模（`departments` 表 + 员工映射），是报告二、三栏的既有分组维度。
- 目标模板《聊天分析报告_2026-09-21_优化版.html》已验证：工具条（chips + 搜索 + 计数）、客户端分页、按栏导出 CSV、需求清单按组分块 + 客户名跳转筛选。

## Goals / Non-Goals

**Goals:**

- 平台页与分享页共用同一信息架构：左侧栏目导航 + 内容区切换 + 平滑动画，栏目集以「需求分析清单」替换「诉求内容分析」。
- 需求清单全链路：LLM 抽取 → 落库 → 查询接口 → 平台/分享页展示 → 筛选 → 导出。
- 全栏目导出（平台 xlsx / 分享页 CSV）与各栏目筛选，导出应用筛选。
- 前端从 974 行单文件拆为可维护的组件结构，同时保持既有懒加载/缓存语义。

**Non-Goals:**

- 不迁移、不清洗历史 `demand_analysis_json` 数据（列保留，前端不再消费）。
- 不实现企微会话深链跳转（模板中的 weworkChatUrl 为演示占位）；客户追溯仅到「超时清单筛选 + 聊天记录页跳转」。
- 不为客户端筛选栏目引入服务端分页（数据量为单报告 JSON，量级小）。
- 不做需求清单的人工编辑/状态流转（排期管理属后续能力）。
- 月报不新增 LLM 栏目（需求清单仅日报）。

## Decisions

### D1. 需求清单复用 demand 维度的 LLM 槽位，新增 `requirement_analysis_json` 列

将 `_analyze_dimensions` 中 demand 维度替换为 requirement 抽取：同一批次上下文、同一次调用预算，仅换 prompt 与输出 schema（`agents/chat_analysis_report/{prompts,schemas}.py`）。LLM 成本与调用量不变（生产 deepseek-v4-flash 基线不受影响）。

- 输出 schema：`items: [{issue_summary, requirement, priority(P1|P2|P3), module, group, customers: [{name, room_name}]}]`；组候选由 `DepartmentRepository` 活跃部门列表注入 prompt（动态枚举，新增部门自动纳入），无法判断归「待定」。
- 落库结构：`{groups: [{group_name, items: [...]}], summary: {group_count, item_count, p1_count, customer_count}}`，summary 由服务端计算（不信任 LLM 自报数）。
- Alembic 新增列（nullable JSON，`demand_analysis_json` 保留不动）。
- **替代方案**：保留 demand 分析再后处理提炼 —— 多一次 LLM 调用与两份数据，收益低，弃用。

### D2. 前端拆分为「导航壳 + 栏目组件」结构

`ChatAnalysisView.vue` 保留为页面壳（顶部筛选卡 + 日报/月报切换 + 分享推送），主体拆分：

```
views/chat-analysis/
  ChatAnalysisView.vue          # 壳：筛选卡 + 布局 + 日期/时段状态
  components/SectionNav.vue     # 左侧导航（n-menu，无数据角标，月报栏目集切换）
  components/SectionStage.vue   # 内容区 + <Transition> 切换动画
  sections/OverviewSection.vue  # 一览图 KPI
  sections/StaffTimelinessSection.vue
  sections/GroupReplyStatsSection.vue
  sections/TimeoutSection.vue         # 服务端筛选 + 分页 + 导出
  sections/BehaviorSection.vue
  sections/RequirementSection.vue     # 组/优先级/模块 chips + 搜索 + 客户跳转
  sections/ServiceQualitySection.vue  # 类型筛选 + 搜索
  sections/ProductIssuesSection.vue
  sections/CustomerVolumeSection.vue
  composables/useSectionState.ts      # 选中栏目、懒加载缓存、筛选状态、重置语义
  composables/useSectionFilters.ts    # 客户端筛选通用逻辑（chips/搜索/计数）
```

- 导航用 `n-layout` + `n-layout-sider`（collapsed 窄屏抽屉化）+ `n-menu`；动画用 Vue `<Transition>`（fade + 8px 位移，~250ms ease-out），数据加载不依赖动画完成。
- `useSectionState` 保留既有 `ensureLoaded` 语义（module-status 门控 + 缓存 + 切日期清空），选中栏目存组件状态；切换日期/时段/报告类型时重置为 overview。
- 需求清单客户名点击 → `useSectionState` 切换到 timeout 栏目并注入筛选值（不走路由参数，避免与既有 query 聊天记录跳转混淆）。
- **替代方案**：路由子路径 `/chat-analysis/:section` —— 收益仅深链，成本是路由与懒加载状态同步，弃用（后续可加）。

### D3. 统一导出端点：module 参数 + 栏目筛选参数，工厂化构建 xlsx

扩展 `chat_analysis_export.py` 为按 module 的构建器注册表：每个 module 一个 builder（输入报告定位 + 筛选参数，输出 sheet 定义：表头 + 行 + 列宽），复用既有表头填充、非法字符清洗、列宽样式。

- `POST /chat-analysis/export`：`{date, slot|month, module, filters{...}}`；月报模式校验 module 属于月报子集。
- `module=all`：单工作簿多 sheet（每有数据栏目一个 sheet，sheet 名 = 栏目名）。
- 筛选服务端应用：timeout 走查询层筛选（与查询接口共用 repo 方法）；客户端筛选栏目（requirement/LLM/统计）把前端当前筛选值作为 filters 传入，后端按同口径过滤 —— 单一过滤真源在后端，前端客户端筛选逻辑与之对齐（同一份字段口径）。
- 移除旧 `/chat-analysis/timeout-conversations/export` 与月报变体（前端同变更切换到统一端点；API 仅前端消费，无外部契约）。
- **替代方案**：每栏目独立端点 —— 端点数膨胀且「导出全部」仍需聚合端点，弃用。

### D4. 超时清单服务端筛选下沉 repository 层

`list_timeout_conversations`（repo）增加 keyword（客户名/群名/问题内容 like）、responder、status（timeout/unanswered）参数并返回总数；API 查询与导出共用。月报变体同签名。分页语义不变，筛选变化由前端重置页码。

### D5. 分享页渲染器按模板重写，静态 HTML + 内嵌 JS 控制器

`chat_report_share_html.py` 保持「后端拼静态 HTML」模式（不引入前端框架），按模板移植：

- 布局：左侧固定导航（栏目锚点切换，点击仅显示对应 section，其余 `display:none`）+ 内容区；窄屏 (<768px) 导航收纳为顶部可展开抽屉。
- 动画：切换时内容区 class 驱动 fade/slide 过渡（CSS transition ~250ms），纯 CSS + 少量 JS，无依赖。
- 交互控制器：移植模板的 `makeCtrl` 模式（chips/搜索/计数/客户端分页/组块联动隐藏），每个可筛选栏目一个控制器；需求清单客户名 → 切换到超时清单栏目并注入搜索值（模板已有该交互）。
- 导出：栏目级 CSV（`﻿` BOM）+ 全量合并 CSV，导出当前筛选可见行（读取 DOM 可见行，模板同款实现）。
- `_RENDER_VERSION` 6→7：渲染器升级后，新签发/重生成的分享走新页面；存量有效 token 继续返回旧静态文件直至报告重生成或 30 天过期（spec 已声明 MAY 行为）。
- 数据仍全量内嵌（现状），需求清单 JSON 渲染为分块表格 + `data-*` 属性供 JS 筛选。
- **替代方案**：嵌入 JSON + 前端渲染 —— 需要在静态页复刻一套渲染逻辑，双倍维护，弃用。

### D6. module-status 信号切换 demand → requirement

`/chat-analysis/module-status` 返回键集合改为 `overview/behavior/staff-timeliness/customer-volume/requirement/service-quality/product-issues/timeout`（移除 demand）。前端导航角标直接消费新键。

## Risks / Trade-offs

- [与 `reply-stats-consistency-and-drilldown` 文件级冲突（同一视图、群回复统计区域、repo 层）] → 实施前先落地或 rebase 该变更；本变更 tasks 把前端拆分放在其合并之后执行，冲突面收敛到 `ChatAnalysisView.vue` 首次拆分提交。
- [LLM 归组/优先级不稳定（同名组漂移、P 级口径漂移）] → prompt 注入部门全量枚举 + 少样本锚定 P1-P3 口径；schema 校验失败走既有降级（栏目空 + 空态），不阻塞报告。
- [客户端筛选（前端）与服务端导出过滤口径不一致] → 导出过滤逻辑与前端筛选共用同一字段口径定义；集成测试对拍「页面筛选结果行数 = 导出行数」抽查 timeout 与 requirement 两栏。
- [分享页单文件体积增大（JS 控制器 + 需求清单数据）] → 控制器为通用单实现复用（模板已验证 ~6KB）；超时清单在分享页客户端分页 50 条/页，DOM 行数受控。
- [旧分享链接新旧样式并存期] → 接受（30 天 TTL 自然收敛）；推送文案不变。
- [974 行单文件重构回归风险] → 拆分保持 props/数据流单向，栏目组件仅消费 `useSectionState`；vitest 覆盖导航切换、懒加载缓存、筛选重置、导出触发四类行为；集成测试全量回归。

## Migration Plan

1. 后端先行：alembic 加列 → agent schema/prompt 替换 → service 写入 → module-status 切键 → 新端点（requirements / 统一 export / timeout 筛选）→ 分享渲染器 v7。后端可独立部署（旧前端不消费新键，demand 端点下线前确认无调用）。
2. 前端跟进：视图拆分 + 新布局 + 筛选 + 导出切换统一端点。
3. 回滚：前端回滚即恢复旧布局；后端回滚不影响数据（新列可空、demand 数据未动）；分享页回滚仅需还原渲染器与版本号，已上传新页在报告重生成时被既有失效机制重建。

## Open Questions

- 需求清单 LLM 批次合并时同组去重策略（跨批次同模块需求是否合并为一条）—— 实现期按「不跨批次合并、组内按模块排序展示」先落地，观感不佳再迭代，不影响契约。
