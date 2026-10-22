# Tasks

> 纯前端变更：`cd frontend && npx vitest run` 全绿 + `vue-tsc --noEmit` + `npx vite build` 通过为每个任务验收线。git 提交由用户操作。
> 基线参照 `src/components/common/RoomBindingsDrawer.vue`；盘点证据见 gm-kb/design/code_structure_inventory（2026-10-22）。

## 1. token 层与全局收敛

- [x] 1.1 新建 `src/styles/motion.css`：定义 `--motion-duration-fast/base/slow`（150/200/250ms）与 `--motion-ease` 变量 + 共享类（`.motion-fade` / `.motion-fade-up` / `.motion-list` enter-leave-move 三件套）；`main.ts` 接入全局；单测断言变量与共享类存在
- [x] 1.2 全站时长/缓动收敛：Login/Register 7 处 0.3s → slow token；既有 0.15/0.2/0.25s 声明与 `ease` 缓动改引 token（SectionStage 方向性 ease-in/out 保留语义、仅时长 token 化）；删除 `router/index.ts:96` 无消费者的 `keepAlive: true` 死配置

## 2. 路由与骨架

- [x] 2.1 DefaultLayout 内容区包 `<transition name="page-fade">`（v-slot 写法 + route.path key，离场绝对定位短淡出 ∥ 入场 expo 上滑的无缝交叉，非 out-in）；过渡类挂 motion.css；单测断言路由组件被 Transition 包裹。**修订**：App.vue 出口恢复裸 `<router-view />`——App 级出口渲染整个 DefaultLayout，key 化会导致每次导航整体重建布局（侧栏/菜单展开状态丢失，即用户反馈的"选菜单后侧栏自动折叠"），过渡只保留在内容区
- [x] 2.2 骨架模式落地 7 个 CRUD 页（User/Staff/Department/Role/RegistrationCode/WecomUser/Room）：`firstLoaded` 标志 + NSkeleton 行组首载（`.skeleton-shimmer` 微光）、翻页保持 `:loading` spin、骨架↔表格 `.motion-fade` 切换
- [x] 2.3 ChatRecordView 群列表首载骨架 + 数据/空态切换过渡（替换 v-if 硬切，翻页/换日保留卡片 loading）

## 3. 优先页面动效

- [x] 3.1 ConversationTestView 五处：消息气泡 TransitionGroup 进入过渡、会话列表 TransitionGroup（顺带补上从未有样式的选中态 conv-item--active）、欢迎页↔聊天面板 motion-reveal 切换、附件 tag TransitionGroup、agent 卡补 transition；滚动到底与功能行为不回归
- [x] 3.1a 级联入场落地：HomeView 欢迎卡 + Staff/Department/Room 三个卡片布局页根容器挂 `.motion-stagger`（首载子块按 45ms 步长级联进入）
- [x] 3.2 `.binding-chip-*` 样式提升到 motion.css 全局（补 leave 锚点 position:relative），RoomBindingsDrawer 删本地副本改引全局类；表格内多 chips 展示**修订为不做**——rooms 列表接口仅返回 owner 快照字段、无绑定集合，需后端加字段（跨本变更红线，留待控制中心/后端跟进项）

## 4. 验证

- [x] 4.1 动效相关 vitest 断言补齐（`tests/unit/motion-tokens.spec.ts` 5 例 + `tests/unit/motion-application.spec.ts` 7 例：token 存在 / 路由过渡包裹 / 骨架分支与翻页 loading 保留 / TransitionGroup 容器 / agent 卡 transition / stagger 应用 / 收敛与死配置），`npx vitest run` 138 全绿 + `vue-tsc --noEmit` exit 0 + `npx vite build` exit 0（✓ 8.46s）
