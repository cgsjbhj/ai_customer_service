# Design

## Context

见 proposal.md 的动机。现状关键事实（实测，Playwright 1920×1080）：

- `ConsoleView.vue` 已 693 行，承载 4 张配置卡 + 2 个规则抽屉的全部逻辑。
- 绑定规则抽屉用 `NDynamicInput` 渲染规则行：组件内置的 −/+ 操作按钮（`.n-dynamic-input-item__action`）与自定义「删」按钮并存，实测吃掉 ~88px（行 584px / 容器 672px）。NDynamicInput 无隐藏内置删除按钮的 prop（仅有 `show-sort-button`）。
- 超时规则抽屉已用 `v-for` + `.tr-rule-card` 自绘卡片，但"生效时段"行把 7 个星期复选 + 3 个快捷预设按钮 + 起止时间下拉 + 跨天标签全塞进一个 `flex-wrap: wrap` 行（`.tr-rule-line`），默认 760px 下内容 ~800px 必折行（实测 64px 两行错位）。
- 抽屉 resize 机制本身正常（`v-model:width` + `resizable`，拖拽中行内 grid `1fr/2fr` 会跟随拉伸），用户"不随拖动变化"的体感主要来自：默认宽度下处处折行/拥挤 + 行内容未填满 + 冗余按钮。

## Goals / Non-Goals

**Goals:**

- 两个抽屉默认宽度（720/760px）下所有行完整不折行（生效时段行按组换行除外）。
- 规则行填满抽屉内容宽度，拖宽时实时重排。
- 删除入口唯一、负责人多选不被挤压。
- ConsoleView.vue 瘦身：抽屉模板与样式拆到子组件。

**Non-Goals:**

- 不改 API 契约与后端（`binding-sync.ts`/`reply-timeout.ts` 不动）。
- 不改其他页面（群绑定管理、绑定变更审核）。
- 不做抽屉宽度持久化（localStorage）——保持现状每次打开回到默认宽。

## Decisions

### D1：绑定规则行改用 `v-for` 自绘卡片，弃用 NDynamicInput

NDynamicInput 的内置 −/+ 按钮无法通过 prop 隐藏，且其行容器布局不受控。超时规则抽屉已用 `v-for` + 卡片实现，两处统一为同一套行渲染方式：`v-for="(rule, i) in rules"` + 自绘 grid 行 + 唯一「删」按钮。增行/删行逻辑保留现有 `addRule/removeRule`。

替代方案：用 CSS 强行隐藏 `.n-dynamic-input-item__action`——依赖组件内部类名，naive-ui 升级易碎，弃。

### D2：规则行 grid 配比（绑定规则）

`.rule-row` 从 `110px 1fr 2fr auto` 改为 `minmax(96px, auto) minmax(140px, 1fr) minmax(240px, 2.2fr) auto`——负责人列保底 240px（两人标签不溢出），随抽屉拉伸优先增长；类型列与模式列给上限防过度拉伸。

### D3：生效时段行按功能分三组，组内不折行、组间整组换行

结构：

```
.tr-schedule-row (flex, wrap, gap 12, align-items center)
  ├─ .schedule-group.weekdays   [周一..周日 复选 ×7 + 工作日/周末/每天 预设]  flex-wrap: nowrap
  ├─ .schedule-group.times      [开始 ↓ → 结束 ↓ (+ 跨至次日 tag)]           flex-wrap: nowrap
```

- 星期复选标签缩短为「一 二 三 四 五 六 日」（复选组上下文足以理解，省 ~140px；`weekdayOptions` label 改短文本，title 提示全称）。
- 快捷预设并入星期组（它操作的就是星期集合，语义同组）。
- 起止时间组与星期组之间加竖分隔线（`border-left`）视觉断开，消除"星期嵌在时间框里"的混淆。
- 抽屉收窄时 `.tr-schedule-row` wrap 使**组**换行（组内 nowrap），满足 spec 的"按组换行"场景。
- 「限时生效」复选保持在规则卡片标题行，第三行整体 `v-if="rule.schedule"`。

### D4：说明文案瘦身——长段落改为字段级提示

两个抽屉顶部的两大段 `n-text` 说明改为：一句主旨 + 每个字段用 placeholder/短 hint 承载语义（如负责人框 placeholder「负责人（多选=共担）」已有；群名关键词语义提示已在 spec 要求内，保留在 placeholder + 示例 tooltip）。规则类型的三种模式说明改为类型下拉的 option label 副文本或选中后的行内短提示。

### D5：抽屉拆子组件

新增 `frontend/src/components/console/BindingRulesDrawer.vue` 与 `TimeoutRulesDrawer.vue`，ConsoleView 只保留打开入口与抽屉状态。props 传入 `staffOptions`/`roomNameSuggest` 等既有数据源，emit `saved`。与现有 `RoomBindingsDrawer.vue`（`components/common/`）同风格。

理由：ConsoleView 693 行继续膨胀不可持续；子组件可独立 mount 做 vitest。

## Risks / Trade-offs

- [星期短标签「一~日」单看可读性略降] → 复选 title 提供全称（周一）；快捷预设按钮保留「工作日/周末/每天」全称兜底语义。
- [弃用 NDynamicInput 后回车/粘贴批量等内置行为丢失] → 现有用法未依赖这些能力（纯表单行），风险极低。
- [拆子组件引入 props/emit 接缝] → 接口极窄（staff 列表 + 保存回调），且为 vitest 铺路。
- [grid minmax 配比在小屏（min-width 480）下可能仍挤] → 480px 为抽屉下限，行内允许组换行兜底；不做移动端适配（后台系统）。

## Migration Plan

纯前端，无数据迁移。合并部署即生效；回滚 = revert 前端 commit。

## Open Questions

（无）
