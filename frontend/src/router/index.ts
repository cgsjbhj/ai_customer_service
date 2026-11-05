import { createRouter, createWebHistory } from 'vue-router'
import { useAuth } from '@/composables/useAuth'

// 公开页面白名单 (无需登录即可访问)
const PUBLIC_PATHS = ['/login', '/register']

// 占位页面组件 (开发中提示)
const Placeholder = () => import('@/views/PlaceholderView.vue')

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    // ── 公开页面 (无侧边栏布局) ──────────────────────
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/auth/LoginView.vue'),
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/views/auth/RegisterView.vue'),
    },
    // ── 受保护页面 (带侧边栏布局) ──────────────────────
    {
      path: '/',
      component: () => import('@/layouts/DefaultLayout.vue'),
      children: [
        { path: '', redirect: '/home' },
        // 首页
        {
          path: 'home',
          name: 'home',
          component: () => import('@/views/HomeView.vue'),
        },
        // 企微群聊记录
        {
          path: 'chat-records',
          name: 'chat-records',
          meta: { title: '群聊记录' },
          component: () => import('@/views/chat-records/ChatRecordView.vue'),
        },
        // 聊天分析报告（跨群全局日报）
        {
          path: 'chat-analysis',
          name: 'chat-analysis',
          meta: { title: '聊天分析报告' },
          component: () => import('@/views/chat-analysis/ChatAnalysisView.vue'),
        },
        // 系统中心
        {
          path: 'users',
          name: 'users',
          meta: { title: '用户管理' },
          component: () => import('@/views/users/UserListView.vue'),
        },
        {
          path: 'departments',
          name: 'departments',
          meta: { title: '部门管理' },
          component: () => import('@/views/departments/DepartmentView.vue'),
        },
        {
          path: 'implementation-groups',
          name: 'implementation-groups',
          meta: { title: '实施组管理' },
          component: () => import('@/views/implementation-groups/ImplementationGroupView.vue'),
        },
        {
          path: 'staff',
          name: 'staff',
          meta: { title: '员工管理' },
          component: () => import('@/views/staff/StaffView.vue'),
        },
        {
          path: 'rooms',
          name: 'rooms',
          meta: { title: '群绑定管理' },
          component: () => import('@/views/rooms/RoomView.vue'),
        },
        // 控制中心（动态配置：超时提醒开关/阈值 + 绑定/员工入口聚合）
        {
          path: 'console',
          name: 'console',
          meta: { title: '控制中心' },
          component: () => import('@/views/console/ConsoleView.vue'),
        },
        // 绑定变更审核（binding-sync：群名改名→绑定漂移提案，管理员同意即应用）
        {
          path: 'binding-sync-review',
          name: 'binding-sync-review',
          meta: { title: '绑定变更审核' },
          component: () => import('@/views/binding-sync/BindingSyncReviewView.vue'),
        },
        // 超时记录（reply-timeout-rules：按人提醒留痕 + 回复状态）
        {
          path: 'timeout-records',
          name: 'timeout-records',
          meta: { title: '超时记录' },
          component: () => import('@/views/timeout-records/TimeoutRecordsView.vue'),
        },
        // 组绑定管理已由统一群绑定取代（直访重定向到群绑定管理）
        {
          path: 'binding-groups',
          redirect: { name: 'rooms' },
        },
        {
          path: 'roles',
          name: 'roles',
          meta: { title: '角色权限' },
          component: () => import('@/views/roles/RoleListView.vue'),
        },
        {
          path: 'registration-codes',
          name: 'registration-codes',
          meta: { title: '授权码管理' },
          component: () => import('@/views/registration-codes/RegistrationCodeListView.vue'),
        },
        // 会话挖掘
        {
          path: 'conversations',
          name: 'conversations',
          meta: { title: '对话浏览器' },
          component: () => import('@/views/conversations/ConversationTestView.vue'),
        },
        {
          path: 'pending-qa',
          name: 'pending-qa',
          meta: { title: '待提炼问答' },
          component: Placeholder,
        },
        {
          path: 'knowledge',
          name: 'knowledge',
          meta: { title: '已入库知识' },
          component: () => import('@/views/knowledge/KnowledgeView.vue'),
        },
        {
          path: 'wecom-users',
          name: 'wecom-users',
          meta: { title: '外部用户' },
          component: () => import('@/views/wecom-users/WecomUserView.vue'),
        },
        // 租户洞察
        {
          path: 'tenant-profile',
          name: 'tenant-profile',
          meta: { title: '画像总览' },
          component: Placeholder,
        },
        {
          path: 'tone-config',
          name: 'tone-config',
          meta: { title: '语气配置' },
          component: Placeholder,
        },
        // 评测工坊
        {
          path: 'simulate',
          name: 'simulate',
          meta: { title: '模拟对话' },
          component: Placeholder,
        },
        {
          path: 'test-records',
          name: 'test-records',
          meta: { title: '测试记录' },
          component: Placeholder,
        },
      ],
    },
    // ── 兜底 ──────────────────────────────────────────
    {
      path: '/:pathMatch(.*)*',
      redirect: '/home',
    },
  ],
})

// 全局前置守卫: 未登录访问受保护页面时重定向到登录页
router.beforeEach((to) => {
  const { isAuthenticated } = useAuth()
  if (PUBLIC_PATHS.includes(to.path)) {
    return true
  }
  if (!isAuthenticated.value) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  return true
})

export default router
