# Proposal

## Why

用户反馈页面交互"太丑、很生硬、没有流畅的动画"。前端结构盘点坐实：全站动效无统一标准——20 处 transition 时长硬编码（7 处越界 0.3s）、三种缓动混用（ease / ease-in / ease-out / ease-in-out）、路由切换全站零过渡、除 RoomBindingsDrawer 外所有列表页仅有 loading spin 无骨架屏。RoomBindingsDrawer（unified-room-binding 已落地）已确立 150–250ms 统一缓动的标准基线，本变更将该标准推广至全站。

## What Changes

- 新增**动效 token 层（两档体系）**：微交互档 CSS 变量（150/200/250ms + 标准缓动）+ **舞台档**（320ms + expo-out 长缓动曲线，参考 bienvillecapital.com / toolofna.com 的"丝滑"签名）+ 级联交错步长（stagger 45ms），配套共享过渡类，接入全局样式
- **全局路由无缝交叉过渡**：DefaultLayout 的 `<router-view>` 包 `<Transition>`——离场短淡出与入场 expo 上滑重叠，消除 out-in 空拍与硬切
- **级联入场编排**：并列内容块（卡片组/表单分组）按交错步长依次进入（首载一次性）
- **数据加载骨架模式**：确立"首载微光骨架屏 / 翻页保留 spin"标准，落地 7 个 CRUD 列表页 + ChatRecordView 群列表
- **列表/内容增删过渡**：ConversationTestView 五处（消息气泡进入、会话删除 TransitionGroup、欢迎页↔聊天面板切换、附件 tag 增删、agent 卡补 transition）；RoomView 表格绑定 chips 接入 TransitionGroup
- **越界收敛**：auth 页 7 处 0.3s 时长与全站散落时长收敛到 token；缓动统一（保留 auth 背景装饰动画的长周期 keyframes 不动）
- 删除从未生效的死配置 `router/index.ts` 的 `keepAlive: true` meta（router-view 未包 KeepAlive；实现 KeepAlive 属行为变化，归结构专项另行决策）

## Capabilities

### New Capabilities

- `frontend-motion`: 全站交互动效标准——token 层、路由过渡、加载骨架模式、列表增删过渡的统一行为约束

### Modified Capabilities

（无——既有 capability 的 spec 需求均不变；RoomBindingsDrawer 基线已随 unified-room-binding 归档固化）

## Impact

- **前端**：`src/styles/`（新 token 文件）、`App.vue` / `DefaultLayout.vue`（路由过渡）、`ConversationTestView.vue`、`ChatRecordView.vue`、`RoomView.vue`、7 个 CRUD 列表页（User/Staff/Department/Role/RegistrationCode/WecomUser/Room 共用骨架模式）、`LoginView.vue` / `RegisterView.vue`（时长收敛）
- **后端**：零改动（红线：不碰 /backend）
- **不做**：ConversationTestView 组件拆分（905 行，归结构专项）；主题色收敛（main.css #18a058 vs App.vue #2d8cf0 分裂，归结构专项）；KeepAlive 实现
- **测试**：vitest 新增动效断言（token 变量存在、路由过渡包裹、骨架渲染、TransitionGroup 容器类），全量绿 + vue-tsc + build
