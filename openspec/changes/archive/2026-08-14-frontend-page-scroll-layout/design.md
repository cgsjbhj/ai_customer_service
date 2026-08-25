## Context

内容区 `DefaultLayout.vue` 的 `n-layout-content` 未做高度约束，页面内容自然生长、超过视口即溢出产生窗口滚动条。代码库已有正确范式：`conversations/ConversationTestView.vue` 用 `height: calc(100vh - 104px)` + flex 纵向布局 + `flex:1; min-height:0` 实现内容区内部滚动。naive-ui 2.44.1 的 `n-data-table` 支持 `flexHeight` 属性（表格随容器 flex 撑满并内部滚动）。

## Goals / Non-Goals

**Goals:**
- 提供一个可复用、页面按需包裹的滚动布局组件 `PageLayout`。
- 4 个目标页面不再出现窗口滚动条，表格随窗口高度自适应撑满。

**Non-Goals:**
- 不改全局 `DefaultLayout`（避免波及其他页面）。
- 不改「对话浏览器」等已自设高度的页面。

## Decisions

### 1. 新建 `PageLayout` 组件而非改全局布局

页面按需包裹，避免强迫所有页面统一滚动行为。语义：固定 header/footer + 可滚动 body，三个 slot 满足「搜索条固定 + 表格滚动 + 分页固定」的常见后台布局。

### 2. 高度用 `calc(100vh - 104px)`

104 = 顶栏 64 + content padding 40（20×2），与 ConversationTestView 一致，沿用既有常量并加注释说明来源。

### 3. 表格 `:max-height="600"` → `:flex-height`

表格高度由容器决定，窗口变高表格即变高；表头固定、表体内部滚动。表格卡片需配合 `flex:1; min-height:0` 才能让 `flexHeight` 撑满。

## Risks / Trade-offs

- [104px 为硬编码布局常量] → 顶部注释说明来源；顶栏高度变化需同步。
- [flexHeight 依赖卡片 `flex:1; min-height:0`] → 组件 body 采用 flex 列布局，实现时统一卡片结构。

## Migration Plan

纯前端重构，无数据迁移；回滚即 revert 前端改动。
