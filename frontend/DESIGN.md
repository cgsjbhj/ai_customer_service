---
version: '2.1.0'
name: Naive-UI-Admin Design System
description: Naive UI Admin 是一个基于 Naive UI 设计语言构建的企业级中后台管理系统的设计体系。它以 Naive UI 的原始设计令牌为基础，向上叠加了一套面向管理后台的特化设计决策：深色侧边栏 + 浅色内容区的经典管理后台画布二分法、以蓝色（#2d8cf0）为主品牌色的 18 色调色板系统、三种导航模式（vertical / horizontal / horizontal-mix）的空间组织策略，以及基于页面过渡动画和标签页系统的微交互层。整个系统以"功能可见性优先"为核心原则——每个 UI 元素的存在都服务于管理任务的高效完成，装饰性效果被严格约束在过渡动画和必要的情感化反馈中。

colors:
  primary: '#2d8cf0'
  primary-hover: '#4a9ef5'
  primary-pressed: '#1a6ed4'
  primary-suppl: '#2d8cf0'
  sidebar-dark-bg: '#001529'
  sidebar-dark-text: '#ffffffb3'
  sidebar-dark-active: '#2d8cf0'
  sidebar-light-bg: '#ffffff'
  sidebar-light-text: '#515a6e'
  header-bg: '#ffffff'
  header-text: '#515a6e'
  content-bg: '#f5f7f9'
  content-bg-dark: '#101014'
  card-bg: '#ffffff'
  card-bg-dark: '#1e1e1e'
  border-light: '#e8eaec'
  border-dark: '#333335'
  text-primary: '#333639'
  text-secondary: '#515a6e'
  text-tertiary: '#808695'
  text-disabled: '#c2c2c2'
  success: '#18a058'
  warning: '#f0a020'
  error: '#d03050'
  info: '#2080f0'
  tag-bg: '#f0f0f0'
  mask-bg: 'rgba(0, 0, 0, 0.4)'

typography:
  page-title:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 1.33
    letterSpacing: 0
  card-title:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: 0
  section-title:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 1.5
    letterSpacing: 0
  body:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.57
    letterSpacing: 0
  body-strong:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 1.57
    letterSpacing: 0
  caption:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: 0
  table-header:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 1.57
    letterSpacing: 0
  menu-label:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: 0
  tab-label:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: 0
  button-label:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.0
    letterSpacing: 0
  badge:
    fontFamily: "v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.0
    letterSpacing: 0

rounded:
  none: 0
  sm: 2px
  base: 4px
  md: 8px
  lg: 12px
  xl: 16px
  full: 9999px

spacing:
  none: 0
  xxs: 4px
  xs: 8px
  sm: 12px
  md: 16px
  lg: 24px
  xl: 32px
  xxl: 48px

components:
  sidebar-dark:
    backgroundColor: '{colors.sidebar-dark-bg}'
    textColor: '{colors.sidebar-dark-text}'
    typography: '{typography.menu-label}'
    itemHeight: 48px
    collapsedWidth: 64px
    expandedWidth: 200px
  sidebar-light:
    backgroundColor: '{colors.sidebar-light-bg}'
    textColor: '{colors.sidebar-light-text}'
    typography: '{typography.menu-label}'
    itemHeight: 48px
    collapsedWidth: 64px
    expandedWidth: 200px
  header-bar:
    backgroundColor: '{colors.header-bg}'
    textColor: '{colors.header-text}'
    typography: '{typography.body}'
    height: 56px
    padding: 0 24px
  tag-bar:
    backgroundColor: '{colors.header-bg}'
    textColor: '{colors.text-secondary}'
    typography: '{typography.tab-label}'
    height: 40px
    tagMinWidth: 80px
    tagHeight: 32px
  content-area:
    backgroundColor: '{colors.content-bg}'
    padding: '{spacing.md}'
    minHeight: calc(100vh - 56px)
  page-card:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.base}'
    padding: '{spacing.lg}'
    borderColor: '{colors.border-light}'
  stat-card:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.base}'
    padding: '{spacing.lg}'
    borderColor: '{colors.border-light}'
    hoverShadow: '0 2px 8px rgba(0, 0, 0, 0.08)'
  table-container:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.base}'
    padding: '{spacing.lg}'
  form-card:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.base}'
    padding: '{spacing.lg}'
  button-primary:
    backgroundColor: '{colors.primary}'
    textColor: '#ffffff'
    typography: '{typography.button-label}'
    rounded: '{rounded.sm}'
    height: 34px
    padding: 0 20px
  button-default:
    backgroundColor: '#ffffff'
    textColor: '{colors.text-primary}'
    typography: '{typography.button-label}'
    rounded: '{rounded.sm}'
    height: 34px
    padding: 0 20px
    borderColor: '{colors.border-light}'
  button-danger:
    backgroundColor: '{colors.error}'
    textColor: '#ffffff'
    typography: '{typography.button-label}'
    rounded: '{rounded.sm}'
    height: 34px
    padding: 0 20px
  button-sm:
    height: 28px
    padding: 0 14px
    fontSize: 12px
  button-lg:
    height: 40px
    padding: 0 24px
  input-field:
    backgroundColor: '#ffffff'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.sm}'
    height: 34px
    padding: 0 12px
    borderColor: '{colors.border-light}'
  modal-overlay:
    backgroundColor: '{colors.mask-bg}'
  modal-container:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.md}'
    padding: '{spacing.lg}'
  drawer-container:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    padding: '{spacing.lg}'
  tag-chip:
    backgroundColor: '{colors.tag-bg}'
    textColor: '{colors.text-secondary}'
    typography: '{typography.badge}'
    rounded: '{rounded.sm}'
    height: 22px
    padding: 0 8px
  dropdown-menu:
    backgroundColor: '{colors.card-bg}'
    textColor: '{colors.text-primary}'
    typography: '{typography.body}'
    rounded: '{rounded.sm}'
    padding: 4px 0
    boxShadow: '0 2px 8px rgba(0, 0, 0, 0.12)'
---

## 概述

Naive UI Admin 是一个面向企业级中后台管理场景的设计体系，它构建在 Naive UI 的原始设计令牌之上，但不简单地等同于 Naive UI 的默认主题。该体系做出了一系列明确的管理后台特化设计决策：

**画布二分法**是该体系最核心的空间组织原则。整个界面被划分为两个功能区域：左侧（或顶部）的导航画布和右侧的内容画布。导航画布在默认配置下使用深色背景（`{colors.sidebar-dark-bg}` — `#001529`），为菜单层级提供一个沉浸式的、低干扰的视觉环境；内容画布使用浅灰色背景（`{colors.content-bg}` — `#f5f7f9`），为数据密集型操作（表格、表单、仪表盘）提供高对比度的操作表面。这种深浅二分法不是装饰性的——它服务于管理后台的核心需求：让用户在导航和操作之间快速切换而无需适应不同的视觉上下文。

**品牌色系统**以蓝色（`{colors.primary}` — `#2d8cf0`）作为主品牌色，并提供了 18 种预设主题色供用户自由切换。这 18 种颜色涵盖蓝、青、绿、橙、红、紫、粉等色系——从深蓝 `#0960bd` 到亮粉 `#FF3D68` 再到纯黑 `#171010`——每一种都设计为可以作为主品牌色独立使用。悬停和按下状态通过 6% 的明度衰减自动派生，确保交互状态的一致可预测性。

**导航三维模式**是该体系的另一个关键设计特征。Vertical 模式将菜单固定在左侧侧边栏（经典管理后台布局），Horizontal 模式将菜单置于顶部导航栏（最大化内容区域的水平空间），Horizontal-Mix 模式则将一级菜单置于顶部、次级菜单置于左侧——三种模式共享同一套路由和权限系统，允许同一套代码库在不同信息架构密度的场景间无缝切换。侧边栏支持折叠到 64px 的图标模式，在空间受限时仍保持导航可达性。

**微交互层**由三个子系统组成：多标签页栏（标签页式页面切换，支持拖拽排序、右键上下文菜单和持久化恢复）、页面过渡动画（6 种可选动画，默认使用 zoom-fade 渐变效果）、以及锁屏机制（在无操作 3600 秒后自动锁定屏幕）。这些微交互不是点缀——标签页系统是管理后台多任务工作流的刚需，锁屏是企业数据安全的基本要求。

**关键设计特征：**

- 深色侧边栏 (`{colors.sidebar-dark-bg}`) + 浅色内容区 (`{colors.content-bg}`) 的经典画布二分法，是管理后台可读性与导航效率的最优解。
- 18 色调色板系统，悬停/按下状态由 `lighten()` 函数自动派生，保证所有主题色下的交互一致性。
- 三种导航模式 (Vertical / Horizontal / Horizontal-Mix) 共享同一路由-权限管道，架构层面零冗余。
- 多标签页系统是页面级工作流的核心载体，支持持久化恢复——用户刷新后标签状态不丢失。
- Naive UI 的 `NConfigProvider` 主题覆盖机制将主品牌色注入整个组件树，任意组件的 primaryColor 随设置实时响应。
- Tailwind CSS 作为原子化 CSS 补充层，承担 Naive UI 组件之外的间距、布局和快速原型工作。
- 全局路由过渡动画通过 `<router-view>` 的 `<transition>` 包装实现，仅在非移动端模式下启用。
- 权限系统支持 FIXED（前端静态路由过滤）和 BACK（后端动态菜单下发）两种模式，两种模式对 UI 层完全透明。

## 颜色

### 品牌色与功能色

- **主品牌色** (`{colors.primary}` — `#2d8cf0`): 默认主题色。应用于主按钮、侧边栏选中态、加载条、链接和所有需要强调的交互元素。悬停态和按下态通过 `lighten(primary, 6%)` 自动计算，确保在 18 色调色板的任意颜色下都能产生视觉上一致的明度偏移。
- **成功色** (`{colors.success}` — `#18a058`): 成功状态、正向指标、操作成功反馈。
- **警告色** (`{colors.warning}` — `#f0a020`): 警告提示、待处理状态、需要注意的操作。
- **错误色** (`{colors.error}` — `#d03050`): 错误状态、删除操作、危险按钮、表单验证失败。
- **信息色** (`{colors.info}` — `#2080f0`): 信息提示、帮助文本、中性状态标记。

### 表面色

- **侧边栏深色背景** (`{colors.sidebar-dark-bg}` — `#001529`): 默认导航主题下的侧边栏背景。深色纯粹、不掺杂色相偏移，为白色和蓝色元素提供最大对比度。
- **侧边栏深色文字** (`{colors.sidebar-dark-text}` — `#ffffffb3`): 菜单项默认文字，约 70% 不透明度的白色，在深色背景上产生层级分明的视觉——选中项使用纯白加主品牌色左边框标记。
- **侧边栏浅色背景** (`{colors.sidebar-light-bg}` — `#ffffff`): 浅色导航主题的侧边栏背景。
- **侧边栏浅色文字** (`{colors.sidebar-light-text}` — `#515a6e`): 浅色导航主题的菜单文字。
- **顶栏背景** (`{colors.header-bg}` — `#ffffff`): 顶部导航栏背景，始终为白色，在深色侧边栏和浅色内容区之间形成清晰的视觉锚点。
- **内容区背景** (`{colors.content-bg}` — `#f5f7f9`): 主内容区域背景。浅灰调提供了恰到好处的中性底色——足以区分卡片和背景，但又足够浅以不抢夺数据内容的注意力。
- **深色模式内容区背景** (`{colors.content-bg-dark}` — `#101014`): 深色主题下的内容区域背景，接近纯黑但保留微弱的蓝灰底调。
- **卡片背景** (`{colors.card-bg}` — `#ffffff`): 所有卡片、表格容器、表单区块的表面色。
- **深色模式卡片背景** (`{colors.card-bg-dark}` — `#1e1e1e`): 深色主题下的卡片表面。
- **标签背景** (`{colors.tag-bg}` — `#f0f0f0`): 标签/芯片组件的默认背景色。

### 边框色与分割线

- **浅色边框** (`{colors.border-light}` — `#e8eaec`): 卡片边框、表格分割线、输入框边框、默认按钮边框。统一使用同一色值，避免视觉噪音。
- **深色边框** (`{colors.border-dark}` — `#333335`): 深色主题下的边框色。

### 文字层级

| Token                     | 色值      | 用途                                         |
| ------------------------- | --------- | -------------------------------------------- |
| `{colors.text-primary}`   | `#333639` | 主要文字：页面标题、卡片标题、正文、表格数据 |
| `{colors.text-secondary}` | `#515a6e` | 次要文字：描述文本、标签栏文字、辅助说明     |
| `{colors.text-tertiary}`  | `#808695` | 三级文字：占位符、禁用态文字、面包屑分隔符   |
| `{colors.text-disabled}`  | `#c2c2c2` | 禁用态文字                                   |

### 遮罩

- **遮罩背景** (`{colors.mask-bg}` — `rgba(0, 0, 0, 0.4)`): 模态框、抽屉、对话框的遮罩层。40% 不透明度的黑色在几乎所有背景上都可清晰区分层级。

## 字体排印

### 字体系列

Naive UI Admin 使用 Naive UI 的原生字体栈 `v-sans`，这是一个针对中文显示优化的系统字体栈：

```
v-sans, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif
```

- **v-sans**: Naive UI 定义的 CSS 变量，解析为针对不同操作系统的优化字体栈。
- **适用性**: 中文正文使用系统默认中文字体（苹方 / 微软雅黑），英文和数字使用 SF Pro Text / Segoe UI，确保在任何平台上都使用该平台的最优渲染字体。
- **等宽字体**: 代码块和技术数据使用 `v-mono`（`SFMono-Regular, Menlo, Monaco, Consolas, monospace`）。

### 层级

| Token                        | 字号 | 字重 | 行高 | 用途                                           |
| ---------------------------- | ---- | ---- | ---- | ---------------------------------------------- |
| `{typography.page-title}`    | 24px | 600  | 1.33 | 页面主标题（如"系统设置"、"仪表盘"）           |
| `{typography.card-title}`    | 18px | 600  | 1.4  | 卡片标题、模态框标题、抽屉标题                 |
| `{typography.section-title}` | 16px | 600  | 1.5  | 区块小标题（如卡片内的 section header）        |
| `{typography.body}`          | 14px | 400  | 1.57 | 全局默认正文字号：表格数据、表单标签、描述文本 |
| `{typography.body-strong}`   | 14px | 600  | 1.57 | 强调正文（如表格中的关键数字、统计数值）       |
| `{typography.caption}`       | 12px | 400  | 1.5  | 辅助说明文字、时间戳、面包屑                   |
| `{typography.table-header}`  | 14px | 600  | 1.57 | 表格列头                                       |
| `{typography.menu-label}`    | 14px | 400  | 1.5  | 侧边栏和顶部菜单项                             |
| `{typography.tab-label}`     | 14px | 400  | 1.5  | 多标签页栏中的标签名称                         |
| `{typography.button-label}`  | 14px | 400  | 1.0  | 按钮内文字                                     |
| `{typography.badge}`         | 12px | 400  | 1.0  | 标签/徽章/芯片文字                             |

### 排版原则

- **14px 正文是管理后台的黄金基准。** 管理后台以数据密度为核心需求，14px 在可读性和信息密度之间取得了最优平衡。所有 Naive UI 组件默认使用 14px 正文，项目不偏离这一约定。
- **600 字重是加粗的唯一选择。** 不使用 bold（700）——600（semi-bold）在中文环境下提供足够的视觉区分度，同时不会像 700 那样在密集文本中显得过于沉重。
- **行高遵循 Naive UI 默认值。** 正文 1.57、标题 1.33–1.5，不自定义覆盖——这些值是 Naive UI 设计团队针对中英文混排优化的结果。
- **不引入额外的字体族。** 项目不在 Naive UI 的 `v-sans` 字体栈之外引入 Google Fonts 或自定义字体。管理后台的场景决定了字体应最大限度地利用用户设备的本地字体，减少网络请求，确保渲染性能。

## 布局

### 间距系统

- **基准单位**: 4px（继承 Naive UI 的 4px 栅格）。
- **令牌**: `{spacing.none}` 0 · `{spacing.xxs}` 4px · `{spacing.xs}` 8px · `{spacing.sm}` 12px · `{spacing.md}` 16px · `{spacing.lg}` 24px · `{spacing.xl}` 32px · `{spacing.xxl}` 48px。
- **页面内边距**: 内容区与页面边界之间统一使用 `{spacing.md}` 16px 的内边距，形成从屏幕边缘到卡片表面的连续空间层次。
- **卡片内边距**: 标准卡片使用 `{spacing.lg}` 24px；紧凑型卡片（如统计卡片）使用 16–20px。
- **组件间距**: 同一行内的按钮/输入框之间使用 8–12px；上下区块之间使用 `{spacing.lg}` 24px。

### 栅格与容器

- **侧边栏宽度**: 展开态 `200px`，折叠态 `64px`。200px 为中文菜单项提供了舒适的展示空间（通常 4–6 个中文字符），64px 则仅保留图标。
- **顶栏高度**: `56px`，为面包屑、操作图标和用户头像提供足够的垂直空间，同时不过度消耗垂直屏幕资源。
- **多标签栏高度**: `40px`，标签本身高度 `32px`。
- **移动端断点**: `800px`（可配置）。低于此宽度时，侧边栏转换为 `n-drawer` 覆盖层，导航模式自动调整为移动端优化布局。
- **内容区最小高度**: `calc(100vh - 56px)` — 顶栏以下的所有剩余空间，确保即便内容不足时背景色也能填充整个视口。
- **Tailwind 响应式断点**: 继承 Tailwind 默认断点 — `sm: 640px`, `md: 768px`, `lg: 1024px`, `xl: 1280px`, `2xl: 1536px` — 用于细粒度的响应式微调。

### 三种导航布局模式

#### Vertical 模式（默认）

侧边栏固定在左侧（深色背景），顶栏横跨剩余宽度。这是经典的中后台布局——导航在左，操作在上，内容居中。适合 5–20 个一级菜单项的场景。

#### Horizontal 模式

菜单栏横跨顶部（在顶栏下方），侧边栏完全消失。内容区域获得最大水平空间。适合菜单项较少（≤ 5 个一级菜单）、需要宽表格或复杂仪表盘的场景。

#### Horizontal-Mix 模式

一级菜单在顶部横向排列，选中后次级菜单出现在左侧侧边栏中。这是信息架构较深时的最优解——顶部提供全局导航，侧边栏提供局部上下文。适合 3–8 个一级菜单、每个下有 3–10 个子菜单的场景。

### 留白哲学

管理后台的留白是功能性的，而非装饰性的。内容区背景色 (`{colors.content-bg}`) 与卡片表面 (`{colors.card-bg}`) 之间的 16px 间距形成了清晰的内容边界——这不是为了"呼吸感"，而是为了让用户在密集数据中快速定位信息区块。表格和表单内部使用紧凑的间距（8–12px），因为管理任务的核心 KPI 是操作效率而非视觉享受。唯一允许宽松留白的区域是结果页面（成功/失败/信息）和异常页面（403/404/500），这些页面通过大幅留白和居中布局来舒缓用户的挫败情绪。

## 高程与深度

Naive UI Admin 的高程系统直接继承 Naive UI 的阴影令牌，不做自定义覆盖：

| 层级 | 处理方式                                                                                           | 用途                                       |
| ---- | -------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| 0    | 无阴影，平坦                                                                                       | 默认表面：卡片、表格、表单区块             |
| 1    | `0 1px 2px -2px rgba(0,0,0,0.08), 0 3px 6px rgba(0,0,0,0.04), 0 5px 12px 4px rgba(0,0,0,0.04)`     | 轻微悬浮：下拉菜单、气泡卡片、选择器弹出层 |
| 2    | `0 3px 6px -4px rgba(0,0,0,0.12), 0 6px 16px rgba(0,0,0,0.08), 0 9px 28px 8px rgba(0,0,0,0.05)`    | 中等悬浮：模态框                           |
| 3    | `0 6px 16px -9px rgba(0,0,0,0.08), 0 9px 28px rgba(0,0,0,0.05), 0 12px 48px 16px rgba(0,0,0,0.03)` | 重度悬浮：抽屉                             |

### 管理后台语境下的高程使用原则

- **卡片不做投影。** 管理后台的卡片通过背景色差（`{colors.card-bg}` 白色 vs `{colors.content-bg}` 浅灰）而非阴影来区分。在数据密集场景中，阴影只会增加视觉噪音。
- **弹出层使用 8px 的默认偏移。** 下拉菜单和选择器弹出时距离触发器 8px，在保持关联性的同时提供明确的层级分隔。
- **模态框使用遮罩层 (`{colors.mask-bg}`) 而非仅靠阴影。** 40% 透明度的黑色遮罩比任何阴影都更有效地建立模态上下文。
- **深色模式下阴影不可见，层级完全依赖遮罩和边框。**

## 形状

### 圆角尺度

| Token            | 数值   | 用途                                 |
| ---------------- | ------ | ------------------------------------ |
| `{rounded.none}` | 0      | 无圆角: 表格边缘、分割面板           |
| `{rounded.sm}`   | 2px    | 轻微圆角: 输入框、按钮、选择器、标签 |
| `{rounded.base}` | 4px    | 标准圆角: 卡片、表格容器             |
| `{rounded.md}`   | 8px    | 中等圆角: 模态框、抽屉               |
| `{rounded.lg}`   | 12px   | 较大圆角: 统计卡片（个别场景）       |
| `{rounded.xl}`   | 16px   | 大圆角: 极少使用                     |
| `{rounded.full}` | 9999px | 全圆角: 头像、徽章                   |

### 形状原则

- **2px 圆角是整个系统的默认交互元素圆角。** 按钮、输入框、下拉选择器统一使用 2px —— 这个微小的弧度足够软化直角边缘的生硬感，同时保持管理后台所需的专业和精确气质。
- **卡片使用 4px 圆角。** 比交互元素多 2px，形成微妙的视觉层级——卡片是容器，按钮是行动点，两者不应混淆。
- **不使用 pill 形按钮。** 管理后台的按钮使用 2px 圆角矩形，pill 形按钮更适合消费级产品的情感化表达，与管理后台的工具理性气质不符。
- **头像和徽章使用 `border-radius: 50%` 或 `{rounded.full}`。** 这是系统中唯一使用全圆角的元素。

## 组件

### 侧边栏

**`sidebar-dark`** — 默认导航主题，深色背景侧边栏。

- 背景 `{colors.sidebar-dark-bg}` (`#001529`)，菜单项默认文字 `{colors.sidebar-dark-text}` (`#ffffffb3`)。
- 展开宽度 `{sidebar-dark.expandedWidth}` 200px，折叠宽度 `{sidebar-dark.collapsedWidth}` 64px。
- 选中态：纯白文字 + 左侧 3px 主品牌色 (`{colors.primary}`) 边框标记。
- 悬停态：背景色在深色底上微提亮，文字趋近白色。
- 折叠态显示图标居中，悬停时弹出子菜单浮层（`n-dropdown` 样式）。
- 菜单图标使用 `@vicons/antd` 图标库（Ant Design Icons for Vue 3），尺寸 18–20px。

**`sidebar-light`** — 浅色导航主题。

- 背景 `{colors.sidebar-light-bg}` (`#ffffff`)，菜单项默认文字 `{colors.sidebar-light-text}` (`#515a6e`)。
- 选中态：主品牌色文字 + 主品牌色左边框。
- 其他结构与 dark 变体一致。

### 顶栏

**`header-bar`** — 页面顶部导航栏。

- 背景 `{colors.header-bg}` (`#ffffff`)，高度 56px，水平内边距 24px。
- 左侧：侧边栏折叠/展开按钮（仅在 Vertical 模式下可见）+ 面包屑导航（`{typography.caption}` 层级，含页面图标）。
- 右侧：操作图标组 — 全局搜索、GitHub 链接、全屏切换、锁屏、通知。图标间距 8–12px，悬停时背景变灰。
- 最右侧：用户头像下拉 — 显示用户名 + 头像，下拉菜单包含"个人设置"和"退出登录"。
- 齿轮图标（最右侧）：打开项目配置抽屉（`ProjectSetting`），可调整导航模式、主题色、界面设置。

### 标签栏

**`tag-bar`** — 多标签页导航栏。

- 背景 `{colors.header-bg}` (`#ffffff`)，高度 40px。
- 标签最小宽度 80px，高度 32px，带 2px 圆角。
- 当前激活标签：主品牌色 (`{colors.primary}`) 文字 + 主品牌色底部边框指示器。
- 非激活标签：`{colors.text-secondary}` 文字，悬停时文字趋近主色。
- 标签可拖拽排序（基于 `vuedraggable`）。
- 右键上下文菜单：刷新当前、关闭当前、关闭左侧、关闭右侧、关闭其他、关闭全部。
- 标签状态在 `beforeunload` 时持久化到 `localStorage`，下次访问自动恢复。

### 内容区

**`content-area`** — 主内容渲染区域。

- 背景 `{colors.content-bg}` (`#f5f7f9`)，内边距 16px。
- 内部通过 `<router-view>` 渲染页面组件，被 `<keep-alive>` 包裹以保留标记了 `meta.keepAlive` 的页面状态。
- 页面切换时应用过渡动画：`<transition>` 包裹，动画类型由 `pageAnimateType` 设置控制（默认 zoom-fade）。
- 最小高度 `calc(100vh - 56px)`，在标签栏开启时还需减去 40px 的标签栏高度。
- 当标签栏和面包屑均开启时，内容区实际顶偏移为 56px（顶栏）+ 40px（标签栏）= 96px。

### 卡片

**`page-card`** — 标准页面卡片。

- 背景 `{colors.card-bg}` (`#ffffff`)，边框 `1px solid {colors.border-light}` (`#e8eaec`)，圆角 `{rounded.base}` 4px。
- 内边距 `{spacing.lg}` 24px。
- 可选卡片标题区域：左对齐标题文字 (`{typography.card-title}`，18px / 600) + 右侧操作按钮区。
- 所有列表页、表单页、详情页的内容均包裹在此类卡片中。卡片是管理后台信息架构的基本单元。

**`stat-card`** — 统计指标卡片。

- 与 `page-card` 共享相同的表面样式，额外增加悬停阴影 (`0 2px 8px rgba(0,0,0,0.08)`)。
- 内容布局：左对齐数值（大字号 24–30px / 600 字重）+ 指标名称（14px / `{colors.text-secondary}`）+ 右侧图标或趋势指示器。
- 应用于仪表盘控制台页面的概览统计区。

**`table-container`** — 表格容器。

- 与 `page-card` 共享表面样式，但内部内边距可能根据表格需求调整为 16px 或 0（全宽表格）。
- 表格头部固定：深灰背景（`#fafafa`），列头文字 14px / 600 字重 / `{colors.text-primary}`。
- 表格行高 48px，斑马纹可选，行悬停背景微变（`#f5f7fa`）。
- 分页器固定在表格底部，右对齐。默认每页 10 条，可选 10/20/30/40/50 条。

**`form-card`** — 表单区块。

- 与 `page-card` 共享表面样式。
- 表单标签左对齐或顶部对齐（由具体页面决定），标签文字 `{typography.body}` 14px / `{colors.text-primary}`。
- 表单控件间距：垂直 16–24px，水平标签-输入框间隔 12px。
- 提交按钮区固定在表单底部或跟随最后一个表单项。

### 按钮

Naive UI Admin 使用 Naive UI 的 `n-button` 组件，主要使用以下变体：

**`button-primary`** — 主操作按钮。

- 背景 `{colors.primary}`，文字白色，圆角 `{rounded.sm}` 2px，高度 34px，水平内边距 20px。
- 悬停态：`{colors.primary-hover}`（6% 明度衰减），按下态：`{colors.primary-pressed}`。
- 使用场景：搜索、保存、提交、确认等主要操作。

**`button-default`** — 次级/默认按钮。

- 背景白色，文字 `{colors.text-primary}`，边框 `1px solid {colors.border-light}`，其他尺寸与 primary 一致。
- 使用场景：取消、重置、返回等次要操作。

**`button-danger`** — 危险操作按钮。

- 背景 `{colors.error}`，文字白色。
- 使用场景：删除、移除、注销等不可逆操作。

**`button-sm`** — 小型按钮变体。

- 高度 28px，水平内边距 14px，字号 12px。
- 应用于表格操作列、标签栏和空间受限的场景中。

**`button-lg`** — 大型按钮变体。

- 高度 40px，水平内边距 24px。
- 应用于登录页、结果页等需要强化视觉权重的场景。

**按钮间距规则**: 同一行多个按钮之间保持 8–12px 间距。主操作按钮始终在右侧（符合 Gutenberg 阅读终点原则）。

### 输入框与表单控件

**`input-field`** — 标准文本输入框。

- 背景白色，文字 `{colors.text-primary}` (`#333639`)，字号 `{typography.body}` 14px。
- 圆角 `{rounded.sm}` 2px，高度 34px，水平内边距 12px。
- 默认边框 `1px solid {colors.border-light}` (`#e8eaec`)。
- 聚焦态：边框色变为 `{colors.primary}`，同时出现 0 0 0 2px 的主品牌色淡光晕（`box-shadow`）。
- 禁用态：背景 `#f5f5f5`，文字 `{colors.text-disabled}`。
- 错误态：边框色变为 `{colors.error}`，聚焦光晕也变为错误色。

**其他表单控件**（选择器、日期选择器、级联选择器、数字输入等）共享相同的高度（34px）、圆角（2px）和边框样式，确保所有输入控件在一行中对齐时视觉高度一致。

### 模态框

**`modal-container`** — 标准对话框。

- 背景 `{colors.card-bg}`，圆角 `{rounded.md}` 8px，内边距 24px。
- 标题行：`{typography.card-title}` 18px / 600，标题下方 16px 分隔间距。
- 内容区：`{typography.body}` 14px，最大高度受限于视口。
- 底部按钮区：右对齐，取消按钮（`button-default`）在左，确认按钮（`button-primary`）在右。

### 抽屉

**`drawer-container`** — 侧边抽屉面板。

- 背景 `{colors.card-bg}`，内边距 24px。
- 默认宽度 400px（可配置），从右侧滑入。
- 标题行与模态框一致：18px / 600 字重。
- 应用于项目设置面板、列表详情、筛选条件等场景。

### 标签与徽章

**`tag-chip`** — 内联标签/芯片。

- 背景 `{colors.tag-bg}` (`#f0f0f0`)，文字 `{colors.text-secondary}`，字号 12px。
- 圆角 2px，高度 22px，水平内边距 8px。
- Naive UI 的 `n-tag` 组件支持 type 属性切换颜色：`default` / `info` / `success` / `warning` / `error`，对应五种语义色彩。

### 下拉菜单

**`dropdown-menu`** — 弹出式菜单。

- 背景 `{colors.card-bg}`，圆角 `{rounded.sm}` 2px，纵向内边距 4px。
- 阴影 `0 2px 8px rgba(0,0,0,0.12)`。
- 菜单项高度 36px，水平内边距 12px，悬停时背景变为主品牌色的 10% 透明版本。
- 危险操作菜单项（如"删除"）使用 `{colors.error}` 文字。

### 锁屏

**`lockscreen`** — 全屏锁屏覆盖层。

- 覆盖整个视口，背景使用图片 + 深色半透明遮罩。
- 中央显示当前日期（大字号）、时间（超大字号）和解锁输入框。
- 通过 `<transition name="slide-up">` 从底部滑入。
- 在用户无鼠标操作 3600 秒后自动触发。

### 登录页

- 全屏高度，背景从左侧的品牌展示区过渡到右侧的登录表单区。
- 左侧展示项目 Logo 和 Slogan，使用深色或渐变背景。
- 右侧表单：居中卡片容器，包含用户名、密码输入框和登录按钮 (`button-primary`，加大尺寸)。
- 登录按钮下方有"记住密码"开关。整个页面不显示导航栏或侧边栏（通过路由白名单 `whitePathList` 实现）。

### 异常/结果页

- 居中布局：顶部大尺寸插画（SVG）+ 状态标题 + 描述文字 + 操作按钮。
- 背景使用内容区颜色 `{colors.content-bg}`。
- 插画从 `@/assets/images/exception/` 加载（403.svg, 404.svg, 500.svg）。
- 按钮引导用户返回首页或重试操作。

## 导航模式对比

| 维度         | Vertical（默认）                     | Horizontal           | Horizontal-Mix                 |
| ------------ | ------------------------------------ | -------------------- | ------------------------------ |
| 菜单位置     | 左侧固定侧边栏                       | 顶部导航栏           | 一级顶部 + 次级左侧            |
| 内容区宽度   | 视口宽 - 200px（展开）/ 64px（折叠） | 视口全宽             | 视口宽 - 200px                 |
| 适用菜单数量 | 5–20 个一级菜单                      | ≤ 5 个一级菜单       | 3–8 个一级，每个 3–10 个子菜单 |
| 适合场景     | 功能模块丰富的大型后台               | 功能简洁的工具型后台 | 信息架构深的大型系统           |
| 侧边栏       | 始终可见（可折叠）                   | 不存在               | 一级选中后出现                 |
| 移动端行为   | 侧边栏 → Drawer                      | 顶部菜单 → 汉堡菜单  | 顶部折叠 + 次级 Drawer         |

## 许可与禁止

### 应当

- 始终将数据内容包裹在 `page-card` 中——不要直接在 `content-area` 背景上放置裸表格或裸表单。
- 14px 是正文的标准字号——不要在管理后台页面使用 16px 或更大的正文字号，除非是仪表盘的统计数字。
- 主操作按钮放在右侧（搜索区域的搜索按钮、表单底部的提交按钮、对话框的确认按钮）。
- 使用 Naive UI 的 `n-space` 组件管理组件间距，而不是手写 margin——它保证了整个系统中组件间距的一致性。
- 在深色侧边栏中使用白色/浅色图标（`@vicons/antd`），在浅色侧边栏中使用深色图标。
- 表格操作列中的按钮使用 `button-sm` 变体或 `n-button` 的 `text` 属性以节省空间。
- 开启 `keepAlive` 的页面应当避免在 `onMounted` 中执行一次性副作用（改为使用路由守卫或 watch）。

### 不应

- 不要在管理后台中使用 pill 形按钮或圆角超过 4px 的交互元素——保持工具理性气质。
- 不要自定义 Naive UI 的阴影令牌——默认的 3 级阴影系统已经覆盖了所有管理后台场景。
- 不要在卡片上添加投影——卡片与背景的色差足够区分层级。
- 不要将面包屑和多标签栏同时关闭——用户需要一个页面层级的导航参考点。
- 不要在非 iframe 页面中使用 `target="_blank"` 式的硬跳转——使用 `useGo()` 进行路由内导航，保持标签栏状态一致。
- 不要将权限检查逻辑写在模板中——使用 `v-permission` 指令或 `usePermission()` 组合式函数。
- 不要在深色侧边栏中使用彩色图标——白色 + 选中态蓝色标记是唯一正确的组合。

## 响应式行为

### 断点

| 名称     | 宽度        | 关键变化                                                           |
| -------- | ----------- | ------------------------------------------------------------------ |
| 超宽屏   | ≥ 1600px    | 内容区获得额外水平空间，仪表盘图表可显示更多数据点                 |
| 桌面     | 1200–1599px | 默认布局；侧边栏 200px，剩余空间给内容区                           |
| 小型桌面 | 992–1199px  | 侧边栏可能折叠为图标模式；表格列可能需要隐藏低优先级列             |
| 平板     | 768–991px   | 侧边栏自动转为 n-drawer 覆盖模式；顶部菜单项可能折叠               |
| 移动端   | < 768px     | 全 Drawer 导航；表格转为卡片或水平滚动；操作按钮可能收起到下拉菜单 |

### 移动端适配策略

- 侧边栏在低于 `mobileWidth`（默认 800px）时自动转换为 `n-drawer` 覆盖模式——点击汉堡图标打开，选择菜单项后自动关闭。
- 多标签栏在移动端保持显示，但标签宽度被压缩，超出部分水平滚动。
- 表格在移动端启用水平滚动（`n-data-table` 的 `scroll-x` 属性），不隐藏列——因为管理后台表格的列通常都很关键。
- 表单在移动端从多列布局切换为单列布局。
- 登录页在移动端将左右分栏改为上下堆叠。

### 触控目标

- 所有按钮、菜单项和可交互图标的最小触控区域为 44×44px（通过 `min-height` 和内边距保证）。
- 表格行高 48px，足以在移动端进行精确的点击选择。
- 侧边栏菜单项高度 48px，为手指点击提供充足的触控区域。

## 迭代指南

1. 一次聚焦一个组件。不要同时修改按钮、表格和卡片的样式。
2. 直接引用组件名称和设计令牌（`{colors.primary}`、`{button-primary}`、`{rounded.sm}`）。
3. 新增 Naive UI 组件的变体时，确认 Naive UI 本身是否已经通过 props 支持该变体——绝大多数情况下你不需要写自定义样式。
4. 添加新的预设主题色时，将它追加到 `designSetting.ts` 的 `appThemeList` 数组中，确保 `lighten()` 函数能自动为其生成悬停/按下色。
5. 如果新增一个导航模式，必须在 `projectSetting.ts`、store 和 layout 组件中同步更新。
6. 新增路由模块时，确保在对应路由文件的 `meta` 中填写 `title`、`sort`、`icon` 和 `permissions`（如适用），以保证菜单和权限系统正常工作。
7. 页面正文默认使用 `{typography.body}`（14px）；数字和统计数据可以使用更大的字号（24–30px / 600 字重）来建立信息层级。
8. 深色模式和浅色模式必须同时测试——Naive UI 的 `darkTheme` 会自动处理大部分组件，但自定义样式中的硬编码颜色值（如 `#fff`、`#000`）可能在深色模式下失效。
9. 每个使用 `keepAlive` 的页面必须处理 `onActivated` / `onDeactivated` 生命周期，确保缓存恢复后数据一致。
10. 永远优先使用 Naive UI 原生组件和原生 props 实现功能，避免通过 CSS hack 覆盖组件内部样式。
