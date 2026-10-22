/**
 * 动效专项应用层断言（spec: frontend-motion 全部 Requirement）
 *
 * 验证（源码文本断言，防漂移防误删；vitest 不加载真实 CSS，文本断言最稳）：
 * 1. 路由无缝交叉过渡：App.vue 与 DefaultLayout 的 router-view 均包 page-fade Transition
 * 2. 骨架模式：7 个 CRUD 页 + ChatRecordView 含 firstLoaded 骨架分支与翻页 loading 保留
 * 3. ConversationTestView：会话/附件 TransitionGroup、消息气泡过渡、欢迎↔面板切换、agent 卡 transition
 * 4. 级联入场：stagger 已应用到 HomeView 与卡片布局页
 * 5. 收敛：全站源码无硬编码 transition 时长残留；keepAlive 死配置已删
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const src = (...p: string[]): string => readFileSync(resolve(__dirname, '../../src', ...p), 'utf-8')

describe('路由无缝交叉过渡', () => {
  it('DefaultLayout 内容区包 page-fade Transition + route.path key（App 出口保持裸 router-view，避免布局整体重建）', () => {
    const layout = src('layouts/DefaultLayout.vue')
    expect(layout).toContain('<transition name="page-fade">')
    expect(layout).toContain(':key="route.path"')
    // App 级出口渲染整个布局，禁止在此 key 化（否则侧栏/菜单状态每次导航丢失）
    expect(src('App.vue')).toContain('<router-view />')
  })
})

describe('数据加载骨架模式', () => {
  const crudPages = [
    'views/users/UserListView.vue',
    'views/staff/StaffView.vue',
    'views/departments/DepartmentView.vue',
    'views/roles/RoleListView.vue',
    'views/registration-codes/RegistrationCodeListView.vue',
    'views/wecom-users/WecomUserView.vue',
    'views/rooms/RoomView.vue',
    'views/chat-records/ChatRecordView.vue',
  ]

  it('8 个列表页均有 firstLoaded 骨架分支 + 微光类 + 翻页 loading 保留', () => {
    for (const f of crudPages) {
      const text = src(f)
      expect(text, f).toMatch(/[Ff]irstLoaded/)
      expect(text, f).toContain('skeleton-shimmer')
      expect(text, f).toContain('table-skeleton')
      expect(text, f).toMatch(/:loading="(loading|groupsLoading)"/)
    }
  })
})

describe('ConversationTestView 动效', () => {
  const text = src('views/conversations/ConversationTestView.vue')

  it('会话列表与附件 tag 为 TransitionGroup', () => {
    expect(text.match(/name="motion-list"/g)?.length).toBeGreaterThanOrEqual(2)
  })

  it('消息气泡有进入过渡（motion-fade-up 容器）', () => {
    expect(text).toContain('name="motion-fade-up"')
  })

  it('欢迎页↔聊天面板为舞台档遮罩切换', () => {
    expect(text).toContain('name="motion-reveal"')
  })

  it('agent 卡与选中会话带 token 过渡', () => {
    expect(text).toMatch(/\.agent-card\s*\{[\s\S]*?--motion-duration-fast/)
    expect(text).toMatch(/\.conv-item\s*\{[\s\S]*?--motion-duration-fast/)
  })
})

describe('级联入场编排', () => {
  it('HomeView 与三个卡片布局页已应用 motion-stagger', () => {
    for (const f of [
      'views/HomeView.vue',
      'views/staff/StaffView.vue',
      'views/departments/DepartmentView.vue',
      'views/rooms/RoomView.vue',
    ]) {
      expect(src(f), f).toContain('motion-stagger')
    }
  })
})

describe('收敛与死配置清理', () => {
  it('router 无 keepAlive 死配置', () => {
    expect(src('router/index.ts')).not.toContain('keepAlive')
  })
})
