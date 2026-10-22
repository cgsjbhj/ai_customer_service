# Design

## Context

- 基线参照 `RoomBindingsDrawer.vue`（unified-room-binding 落地）：200ms ease + TransitionGroup + NSkeleton，已在生产验证手感。
- 盘点数据（2026-10-22）：全站 20 处 transition 硬编码、7 处 0.3s 越界（Login/Register）、3 种缓动混用；`App.vue:35` 与 `DefaultLayout.vue:286` 均为裸 `<router-view />`；ConversationTestView 五处 v-if 硬切；除基线抽屉外所有列表页无骨架。
- 约束：纯前端变更，禁碰 `/backend`；不与结构专项（ConversationTestView 拆分、主题色收敛）耦合。

## Goals / Non-Goals

- **Goals**：token 层一次建立全站可引用；路由过渡一处改动全站受益；5 个优先页面动效落地；越界收敛。
- **Non-Goals**：ConversationTestView 组件拆分（结构专项）；KeepAlive 实现（死 meta 直接删除）；主题色统一；CRUD 分页逻辑 composable 抽取（结构专项，骨架模式与其兼容不依赖）。

## Decisions

### D0 风格基线：参考站点的"无缝 + 高级感"签名（2026-10-22 用户追加）

参考 bienvillecapital.com / toolofna.com 的交互语言，提取可在管理后台落地的四个签名：
1. **长缓动 expo-out 曲线**用于大幅面运动（快出缓停的"丝滑"收尾）；
2. **无缝交叉过渡**（离场短淡出与入场滑升重叠，无 out-in 空拍）；
3. **级联交错入场**（并列内容块按步长依次进入的编排感）；
4. **微光骨架**（加载态有生命感）。
不引入：lerp 惯性滚动劫持（管理后台表格场景 + 可访问性成本过高）、视频遮罩（无媒体素材）。

### D1 token 形态：两档体系，全局 CSS 变量 + 共享类，落 `src/styles/motion.css`

- 微交互档：`--motion-duration-fast: 150ms` / `--motion-duration-base: 200ms` / `--motion-duration-slow: 250ms`，缓动 `--motion-ease: cubic-bezier(0.25, 0.8, 0.5, 1)`。
- 舞台档：`--motion-duration-stage: 320ms` + `--motion-ease-stage: cubic-bezier(0.16, 1, 0.3, 1)`（expo-out，参考站签名曲线）。
- 编排：`--motion-stagger: 45ms`（级联入场步长）。
- 共享类：`.motion-fade` / `.motion-fade-up`（微交互档显隐）、`.motion-list`（TransitionGroup 三件套）、`.motion-reveal`（舞台档遮罩揭示：clip-path inset 展开 + expo 曲线，用于大区块切换）、`.motion-stagger > *`（子项级联入场，animation-delay 按 nth-child 递增，仅首载一次）、`.skeleton-shimmer`（骨架微光扫过）、`.page-fade-*`（路由无缝交叉，见 D2）。
- 接入：`main.ts` 在现有全局样式后 import；`:root` 定义变量，暗色主题无需覆盖。

### D2 路由过渡：无缝交叉（离场短淡出 ∥ 入场滑升）

```vue
<router-view v-slot="{ Component }">
  <transition name="page-fade">
    <component :is="Component" :key="route.path" />
  </transition>
</router-view>
```

- 不用 `mode="out-in"`（有空拍，违背无缝目标）：默认同时进出。防布局跳动：`.page-fade-leave-active` 置 `position: absolute; inset: 0`，离场时长取舞台档短份额（~120ms 纯淡出），入场用舞台档 320ms + expo 曲线上移淡入（12px）——旧页先消隐完毕，新页仍在缓停，感知为交叉无空拍。
- 组件须单根（盘点确认）；`:key` 用 route.path 强制触发切换。
- 同样包 App.vue 出口（login/register ↔ 布局整体切换）。
- 滚动位置：过渡不接管滚动，保持路由默认行为。

### D2a 级联入场与微光骨架

- `.motion-stagger`：容器类，子项首次挂载按 `calc(var(--motion-stagger) * n)` 延迟淡入上移（nth-child 覆盖前 12 个，超出不延迟），animation 一次性（`forwards`，无 infinite）。应用于：HomeView 卡片、CRUD 页搜索卡+表格卡、抽屉编辑器分组。
- `.skeleton-shimmer`：在 NSkeleton 行组外包一层，叠加自左向右的微光渐变扫过（2s 循环、低透明度、微交互档缓动），数据到达即随骨架一起卸载。

### D3 骨架模式：页面级 `firstLoaded` 标志 + NCard 层 NSkeleton

- NDataTable 无原生骨架，策略：`firstLoaded = ref(false)`，首载时在表格位置渲染 NSkeleton 组（3–5 行、圆角、宽度递减模拟行密度），数据到达置 true 后以 `.motion-fade` 切回表格。
- 翻页/筛选：不动现有 `:loading` spin 路径，天然满足"翻页不整屏骨架"。
- 7 个 CRUD 页 + ChatRecordView 群列表逐页接入同一模式；不新造包装组件（避免与结构专项的 useCrudTable 抽取冲突，本变更保持每页少量重复）。

### D4 ConversationTestView 五处动效（不拆组件）

- 消息气泡：气泡列表包 TransitionGroup，enter 用 `.motion-fade-up` 基调 + leave 绝对定位防抖动；滚动到底行为不变。
- 会话删除：会话列表 TransitionGroup（复用 `.motion-list`）。
- 欢迎页↔聊天面板：v-if/v-else 换 `<transition name="page-fade" mode="out-in">` 包裹双分支。
- 附件 tag：tag 容器 TransitionGroup。
- agent 卡：`:hover` 样式已有，补 `transition: background-color var(--motion-duration-fast) var(--motion-ease), transform ...`。

### D5 绑定 chips 样式全局化（实施中修订）

- 原计划在 RoomView 表格 cell 内渲染绑定 chips 的 TransitionGroup——**实施时发现数据不可得**：rooms 列表接口仅返回 owner 快照字段（RoomPublic 无绑定集合），多 chips 展示需后端加字段，超出本纯前端变更边界。表格 cell 多 chips 展示留待控制中心/后端跟进。
- 保留部分：`.binding-chip-*` 系列从 RoomBindingsDrawer 提升到 motion.css 全局（补 leave 态 position:relative 锚点，顺带修复抽屉内 leave 漂移隐患），抽屉删除本地副本改引全局类。

### D6 越界收敛与死配置

- Login/Register 的 7 处 0.3s → `var(--motion-duration-slow)`（250ms）；全站既有 0.15/0.2/0.25s 声明改为引用对应 token 变量（行为等价，仅去硬编码）。
- 缓动统一 `var(--motion-ease)`；SectionStage 的 enter ease-out / leave ease-in 属进出场方向性缓动，语义成立，保留但时长改 token 引用。
- `router/index.ts:96` 的 `keepAlive: true` meta 删除（无消费者死配置）。

## Risks / Trade-offs

- **Transition + router-view**：多根组件会告警（盘点确认当前均单根）；`out-in` 使切换多花 ~200ms 离场时间——可接受（换取消除硬切闪跳）。
- **表格 render 内 TransitionGroup**：NDataTable cell 是独立渲染上下文，TransitionGroup 在其中可用（Vue 运行时组件），但需保证 key 稳定，用业务 key 不用索引。
- **骨架屏与首屏白屏权衡**：首载骨架多一次渲染切换，本地接口快时可能一闪而过——`firstLoaded` 切换带淡入过渡，快闪不突兀。

## Migration Plan

纯增量 UI 行为，无数据/接口迁移；vitest 全绿 + vue-tsc + build 通过即达可发布状态。

## Open Questions

无（token 值与页面优先级沿 RoomBindingsDrawer 已验证基线 + 盘点排序）。
