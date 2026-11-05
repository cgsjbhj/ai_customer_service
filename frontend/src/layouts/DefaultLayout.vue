<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NAvatar,
  NButton,
  NCard,
  NDescriptions,
  NDescriptionsItem,
  NDropdown,
  NForm,
  NFormItem,
  NIcon,
  NInput,
  NLayout,
  NLayoutContent,
  NLayoutHeader,
  NLayoutSider,
  NMenu,
  NModal,
  NSpace,
  NSwitch,
  NText,
} from 'naive-ui'
import type { FormInst, FormRules, MenuOption } from 'naive-ui'
import {
  HomeOutlined,
  SettingOutlined,
  TeamOutlined,
  ApartmentOutlined,
  SafetyCertificateOutlined,
  KeyOutlined,
  MessageOutlined,
  SearchOutlined,
  EditOutlined,
  BookOutlined,
  ShopOutlined,
  BarChartOutlined,
  SoundOutlined,
  ExperimentOutlined,
  WechatOutlined,
  UnorderedListOutlined,
  UserOutlined,
  ControlOutlined,
} from '@vicons/antd'
import { message } from '@/plugins/naive-ui'
import { useAuth } from '@/composables/useAuth'
import { changePassword } from '@/api/modules/auth'

const router = useRouter()
const route = useRoute()
const { user, logout, fetchUser } = useAuth()

const collapsed = ref(false)

onMounted(() => {
  if (!user.value) fetchUser()
})

const username = computed(() => user.value?.username ?? '未登录')

async function onLogout(): Promise<void> {
  // 先 await: 内部先 POST /logout 吊销当前 device 会话, 再清本地三 key (失败不阻塞)
  await logout()
  message.success('已登出')
  await router.push('/login')
}

// ── 图标渲染函数 ──────────────────────────────────────
function renderIcon(icon: any) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

// ── NMenu 配置 ────────────────────────────────────────
const menuOptions: MenuOption[] = [
  {
    label: '首页',
    key: 'home',
    icon: renderIcon(HomeOutlined),
  },
  {
    label: '系统中心',
    key: 'system',
    icon: renderIcon(SettingOutlined),
    children: [
      { label: '用户管理', key: 'users', icon: renderIcon(TeamOutlined) },
      { label: '部门管理', key: 'departments', icon: renderIcon(ApartmentOutlined) },
      { label: '实施组管理', key: 'implementation-groups', icon: renderIcon(ApartmentOutlined) },
      { label: '员工管理', key: 'staff', icon: renderIcon(UserOutlined) },
      { label: '群绑定管理', key: 'rooms', icon: renderIcon(WechatOutlined) },
      { label: '控制中心', key: 'console', icon: renderIcon(ControlOutlined) },
      { label: '绑定变更审核', key: 'binding-sync-review', icon: renderIcon(SafetyCertificateOutlined) },
      { label: '超时记录', key: 'timeout-records', icon: renderIcon(BarChartOutlined) },
      { label: '角色权限', key: 'roles', icon: renderIcon(SafetyCertificateOutlined) },
      { label: '授权码管理', key: 'registration-codes', icon: renderIcon(KeyOutlined) },
    ],
  },
  {
    label: '会话挖掘',
    key: 'conversation',
    icon: renderIcon(MessageOutlined),
    children: [
      { label: '群聊记录', key: 'chat-records', icon: renderIcon(WechatOutlined) },
      { label: '聊天分析报告', key: 'chat-analysis', icon: renderIcon(BarChartOutlined) },
      { label: '对话浏览器', key: 'conversations', icon: renderIcon(SearchOutlined) },
      { label: '待提炼问答', key: 'pending-qa', icon: renderIcon(EditOutlined) },
      { label: '已入库知识', key: 'knowledge', icon: renderIcon(BookOutlined) },
      { label: '外部用户', key: 'wecom-users', icon: renderIcon(UserOutlined) },
    ],
  },
  {
    label: '租户洞察',
    key: 'tenant',
    icon: renderIcon(ShopOutlined),
    children: [
      { label: '画像总览', key: 'tenant-profile', icon: renderIcon(BarChartOutlined) },
      { label: '语气配置', key: 'tone-config', icon: renderIcon(SoundOutlined) },
    ],
  },
  {
    label: '评测工坊',
    key: 'evaluation',
    icon: renderIcon(ExperimentOutlined),
    children: [
      { label: '模拟对话', key: 'simulate', icon: renderIcon(WechatOutlined) },
      { label: '测试记录', key: 'test-records', icon: renderIcon(UnorderedListOutlined) },
    ],
  },
]

const activeKey = computed(() => {
  if (route.path === '/home') return 'home'
  return route.name as string
})

const expandedKeys = ref<string[]>([])

function handleMenuUpdate(key: string) {
  router.push({ name: key })
}

// ── 用户下拉菜单 ──────────────────────────────────────
const userDropdownOptions = [
  { label: '个人设置', key: 'profile' },
  { type: 'divider', key: 'd-profile' },
  { label: '退出登录', key: 'logout' },
]

function handleUserDropdown(key: string) {
  if (key === 'profile') openProfile()
  else if (key === 'logout') onLogout()
}

// ── 个人设置 / 修改密码弹窗 ──────────────────────────
const showProfile = ref(false)
const submitting = ref(false)
const formRef = ref<FormInst | null>(null)

interface ProfileForm {
  old_password: string
  new_password: string
  confirm_password: string
}

const profileForm = reactive<ProfileForm>({
  old_password: '',
  new_password: '',
  confirm_password: '',
})

const profileRules: FormRules = {
  old_password: [{ required: true, message: '请输入旧密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '新密码长度至少 6 位', trigger: 'blur' },
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value) => value === profileForm.new_password,
      message: '两次输入的密码不一致',
      trigger: ['blur', 'input'],
    },
  ],
}

function openProfile() {
  profileForm.old_password = ''
  profileForm.new_password = ''
  profileForm.confirm_password = ''
  showProfile.value = true
}

async function submitProfile() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    await changePassword({
      old_password: profileForm.old_password || null,
      new_password: profileForm.new_password,
      confirm_password: profileForm.confirm_password,
    })
    message.success('密码修改成功')
    showProfile.value = false
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <n-layout class="layout-root" has-sider position="absolute">
    <!-- 侧边栏 -->
    <n-layout-sider
      bordered
      :inverted="true"
      :collapsed="collapsed"
      @collapse="collapsed = true"
      @expand="collapsed = false"
      collapse-mode="width"
      :collapsed-width="64"
      :width="220"
      :native-scrollbar="false"
      class="layout-sider"
    >
      <!-- 品牌区 -->
      <div class="sider-brand">
        <span class="brand-icon">
          <n-icon size="22" color="#2d8cf0">
            <MessageOutlined />
          </n-icon>
        </span>
        <span v-show="!collapsed" class="brand-title">智能客服后台</span>
      </div>

      <!-- 菜单 -->
      <n-menu
        :inverted="true"
        :collapsed="collapsed"
        :collapsed-width="64"
        :collapsed-icon-size="22"
        :options="menuOptions"
        :value="activeKey"
        :expanded-keys="expandedKeys"
        @update:value="handleMenuUpdate"
        @update:expanded-keys="expandedKeys = $event"
      />

      <!-- 底部折叠开关 -->
      <div class="sider-footer">
        <div class="collapse-toggle">
          <span v-show="!collapsed" class="toggle-label">折叠菜单</span>
          <n-switch v-model:value="collapsed" size="small" />
        </div>
      </div>
    </n-layout-sider>

    <!-- 主区域 -->
    <n-layout>
      <!-- 顶部栏 -->
      <n-layout-header bordered class="layout-header">
        <div class="header-left">
          <!-- 页面标题 -->
          <span class="page-title">{{
            activeKey === 'home'
              ? '首页'
              : menuOptions
                  .flatMap((o) => (o as any).children || [o])
                  .find((o: any) => o.key === activeKey)?.label || ''
          }}</span>
        </div>

        <div class="header-right">
          <n-dropdown trigger="hover" :options="userDropdownOptions" @select="handleUserDropdown">
            <div class="user-trigger">
              <n-avatar round :size="32" style="background: #2d8cf0; color: #fff; font-weight: 600">
                {{ username.charAt(0).toUpperCase() }}
              </n-avatar>
              <n-text class="user-name-text">{{ username }}</n-text>
            </div>
          </n-dropdown>
        </div>
      </n-layout-header>

      <!-- 内容区域 -->
      <n-layout-content class="layout-content" content-style="padding: 20px;">
        <div class="page-stage">
          <router-view v-slot="{ Component }">
            <transition name="page-fade">
              <component :is="Component" :key="route.path" />
            </transition>
          </router-view>
        </div>
      </n-layout-content>
    </n-layout>

    <!-- 个人设置 / 修改密码弹窗 -->
    <n-modal v-model:show="showProfile" :mask-closable="false">
      <n-card
        class="profile-card"
        title="个人设置"
        :bordered="false"
        role="dialog"
        style="width: 520px"
      >
        <n-descriptions
          label-placement="left"
          bordered
          :column="1"
          size="small"
          class="profile-desc"
        >
          <n-descriptions-item label="用户名">{{ user?.username ?? '—' }}</n-descriptions-item>
          <n-descriptions-item label="昵称">{{ user?.nickname ?? '—' }}</n-descriptions-item>
          <n-descriptions-item label="邮箱">{{ user?.email ?? '—' }}</n-descriptions-item>
          <n-descriptions-item label="角色">{{ user?.role?.name ?? '—' }}</n-descriptions-item>
        </n-descriptions>

        <n-form
          ref="formRef"
          :model="profileForm"
          :rules="profileRules"
          label-placement="top"
          class="profile-form"
        >
          <n-form-item label="旧密码" path="old_password">
            <n-input
              v-model:value="profileForm.old_password"
              type="password"
              show-password-on="click"
              placeholder="请输入旧密码"
            />
          </n-form-item>
          <n-form-item label="新密码" path="new_password">
            <n-input
              v-model:value="profileForm.new_password"
              type="password"
              show-password-on="click"
              placeholder="至少 6 位"
            />
          </n-form-item>
          <n-form-item label="确认新密码" path="confirm_password">
            <n-input
              v-model:value="profileForm.confirm_password"
              type="password"
              show-password-on="click"
              placeholder="请再次输入新密码"
              @keyup.enter="submitProfile"
            />
          </n-form-item>
        </n-form>

        <template #footer>
          <n-space justify="end">
            <n-button @click="showProfile = false">取消</n-button>
            <n-button type="primary" round :loading="submitting" @click="submitProfile"
              >保存</n-button
            >
          </n-space>
        </template>
      </n-card>
    </n-modal>
  </n-layout>
</template>

<style scoped>
.layout-root {
  height: 100vh;
}

/* ---- 侧边栏 ---- */
.layout-sider {
  display: flex;
  flex-direction: column;
}

.sider-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 64px;
  padding: 0 18px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  flex-shrink: 0;
}

.brand-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.brand-title {
  font-size: 16px;
  font-weight: 700;
  color: #fff;
  white-space: nowrap;
  overflow: hidden;
  letter-spacing: 0.5px;
}

/* NMenu 在 collapsed 时居中图标 */
:deep(.n-menu.n-menu--collapsed .n-menu-item-content) {
  justify-content: center;
  padding: 0;
}

:deep(.n-menu.n-menu--collapsed .n-menu-item-content .n-menu-item-content__icon) {
  margin: 0;
}

:deep(.n-menu.n-menu--collapsed .n-menu-item-content-header),
:deep(.n-menu.n-menu--collapsed .n-menu-item-content__arrow) {
  display: none;
}

/* ---- 顶部栏 ---- */
.layout-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 64px;
  padding: 0 20px;
  background: #fff;
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.sider-footer {
  border-top: 1px solid rgba(255, 255, 255, 0.06);
  padding: 10px 16px;
  flex-shrink: 0;
}

.collapse-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.toggle-label {
  font-size: 13px;
  color: rgba(255, 255, 255, 0.55);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* NSwitch 在暗色背景上反色 */
.collapse-toggle :deep(.n-switch__rail) {
  background: rgba(255, 255, 255, 0.2);
}

.collapse-toggle :deep(.n-switch--active .n-switch__rail) {
  background: #2d8cf0;
}

.page-title {
  font-size: 16px;
  font-weight: 600;
  color: #1f2937;
}

.header-right {
  display: flex;
  align-items: center;
}

.user-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 6px;
  transition: background var(--motion-duration-fast) var(--motion-ease);
}

.user-trigger:hover {
  background: #f5f5f5;
}

.user-name-text {
  font-size: 14px;
  color: #333;
}

/* ---- 内容区域 ---- */
.layout-content {
  background: #f5f7f9;
  min-height: 0;
}

/* 路由无缝交叉过渡的定位上下文（leave 态 absolute 叠加锚点） */
.page-stage {
  position: relative;
}

/* ---- 个人设置弹窗 (DESIGN.md: card rounded.lg) ---- */
.profile-card {
  border-radius: 12px;
}

.profile-desc {
  margin-bottom: 20px;
}

.profile-form {
  margin-top: 4px;
}
</style>
