# Design

## Context

分享页由 `chat_report_share_html.py` 服务端渲染为自包含静态 HTML（内联 CSS + 原生 JS，无框架）。现状：`_section_minutes` 把 `minutes_json.groups[].members[].items[]` 全量 flatten 进单个 `.minutes-cards` 网格。页面已有通用筛选控制器（`makeCtrl`，`_JS_TEMPLATE` 内），但其数据源写死为 `table.tbl tbody tr`（表格行），不覆盖卡片流。`minutes_json` 数据契约已含完整组块结构（group_id/group_name/members/stats.zero_submission_members 按组），无需后端数据变更。指标卡与蓝底汇总条为栏目级总览，保持不变。

## Goals / Non-Goals

**Goals:**

- 卡片流按实施组分块、组头带组内统计、默认首组展开其余折叠（原生 `<details>`，零 JS 也可用）
- 类型 chips + 关键字搜索 + 计数，空组块联动隐藏，筛选生效自动展开 / 清空恢复默认折叠
- 旧分享链接自动失效重渲染（`_RENDER_VERSION` 递增）

**Non-Goals:**

- 平台页（frontend）同等改造——代码隔离红线，独立变更跟进
- `minutes_json` 数据契约、导出 xlsx、CSV 导出（纪要栏现状无表格、CSV 本就不含其数据）变更
- 组头内再做成员级折叠（卡片自身已有原文折叠，层级过多反而难用）

## Decisions

1. **组块用原生 `<details open>` 而非 JS 手风风琴**：页面已有 `min-original` 折叠用 `<details>`，一致且无 JS 可用（企微内置浏览器兼容性最稳）。第一个组 `open`，其余不加。备选：JS 手风琴（多写状态管理，无收益）。
2. **复用 `_toolbar_html` 生成工具条，扩展 `makeCtrl` 为通用控制器**而非另写纪要专用控制器：工具条的 `data-dim` chips + `[data-role="search"]` + `[data-count]` 标记协议现成；`makeCtrl` 的行选择器扩为 `table.tbl tbody tr, .min-card`，卡片带 `data-type`（impl/visit）维度属性即可复用匹配逻辑。备选：专用控制器（复制 chips/搜索/计数逻辑，重复代码）。
3. **组块联动隐藏走控制器 apply() 的既有模式**：`.min-group` 组块类比现有 `group-row`（需求清单组标题行）——组内无可见卡片则 `.hidden` 整块；`_toolbar_html` 的计数天然覆盖。组内统计（提交人数/实施/回访条数/未提交人数）在服务端由 `minutes_json` 算好渲染进组头（静态数据，无需 JS 计算）。
4. **筛选生效自动展开、清空恢复默认折叠**：JS 在 apply() 末尾判断"是否有筛选条件"，有则对含命中卡片的 `details.min-group` 置 `open=true`；无则仅保留第一个组 `open`。默认态由服务端渲染标记（首组 `open`），JS 恢复时按"组块序"重置，不额外存状态。
5. **`_RENDER_VERSION` 9→10**：沿用既有失效重渲染机制，无新迁移。

## Risks / Trade-offs

- [`makeCtrl` 扩展后选择器跨表格与卡片，既有栏目回归风险] → 全量单测（`test_chat_report_share_html.py` 覆盖各栏目筛选标记）+ 仅当 section 内存在 `.min-group` 时才启用组块联动分支，表格路径行为不变。
- [`<details>` 在部分旧安卓 webview 的 summary 样式差异] → summary 用自定义样式重置（list-style/marker 去除），已有 `min-original` 同款处理经验。
- [筛选恢复默认折叠与用户手动展开的操作冲突（用户手动展开第二组后触发一次搜索再清空，会回到仅首组）] → 口径即 spec 所述"清空后恢复默认折叠态"，行为可预期，不做用户展开状态记忆。

## Migration Plan

部署即生效：新报告直接新版布局；既有有效 token 的旧静态页在下次签发/复用校验时因 `render_version` 落后自动失效重渲染（既有机制）。回滚=回退代码部署，`_RENDER_VERSION` 回 9 会再次触发重渲染回旧版，无数据风险。
