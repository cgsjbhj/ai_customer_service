<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, FormInst, FormRules } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  deleteUser,
  listUsers,
  resetUserPassword,
  setUserActive,
  updateUser,
} from '@/api/modules/user'
import { listRoles } from '@/api/modules/role'
import type { RolePublic } from '@/api/modules/role'
import type { UserPublic } from '@/api/modules/user'
import { useAuth } from '@/composables/useAuth'

const items = ref<UserPublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')
const roles = ref<RolePublic[]>([])

const pagination = reactive({
  page: 1,
  pageSize: 10,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
})

const editVisible = ref(false)
const editForm = reactive({
  id: 0,
  email: '',
  role_id: null as number | null,
})

const roleOptions = computed(() => roles.value.map((r) => ({ label: r.name, value: r.id })))

const { user } = useAuth()
const isAdmin = computed(() => !!user.value?.role?.is_admin)

const columns: DataTableColumns<UserPublic> = [
  { title: 'ID', key: 'id', width: 80 },
  { title: '用户名', key: 'username' },
  { title: '昵称', key: 'nickname' },
  { title: '邮箱', key: 'email', render: (row) => row.email ?? '-' },
  {
    title: '状态',
    key: 'is_active',
    render: (row) =>
      h(
        NTag,
        { type: row.is_active ? 'success' : 'error', size: 'small' },
        { default: () => (row.is_active ? '启用' : '禁用') },
      ),
  },
  { title: '角色', key: 'role', render: (row) => row.role?.name ?? '-' },
  { title: '创建时间', key: 'created_at' },
  {
    title: '操作',
    key: 'actions',
    width: 340,
    render: (row) => {
      const buttons = [
        h(NButton, { size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
        h(
          NButton,
          { size: 'small', onClick: () => onToggleActive(row) },
          { default: () => (row.is_active ? '禁用' : '启用') },
        ),
      ]
      if (isAdmin.value) {
        buttons.push(
          h(
            NButton,
            { size: 'small', type: 'warning', onClick: () => openReset(row) },
            { default: () => '重置密码' },
          ),
        )
      }
      buttons.push(
        h(
          NPopconfirm,
          { onPositiveClick: () => onDelete(row) },
          {
            default: () => '确认删除该用户？',
            trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
          },
        ),
      )
      return h(NSpace, { size: 8 }, { default: () => buttons })
    },
  },
]

async function load(): Promise<void> {
  loading.value = true
  try {
    const res = await listUsers({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
    })
    items.value = res
    pagination.itemCount =
      (pagination.page - 1) * pagination.pageSize +
      res.length +
      (res.length === pagination.pageSize ? pagination.pageSize : 0)
  } finally {
    loading.value = false
    firstLoaded.value = true
  }
}

async function loadRoles(): Promise<void> {
  const res = await listRoles({ page: 1, page_size: 100 })
  roles.value = res
}

function onSearch(): void {
  pagination.page = 1
  load()
}

function onPageChange(page: number): void {
  pagination.page = page
  load()
}

function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  pagination.page = 1
  load()
}

function openEdit(user: UserPublic): void {
  editForm.id = user.id
  editForm.email = user.email ?? ''
  editForm.role_id = user.role_id
  editVisible.value = true
}

async function onSaveEdit(): Promise<void> {
  await updateUser(editForm.id, {
    email: editForm.email || null,
    role_id: editForm.role_id,
  })
  message.success('已更新')
  editVisible.value = false
  await load()
}

async function onToggleActive(user: UserPublic): Promise<void> {
  await setUserActive(user.id, !user.is_active)
  message.success(user.is_active ? '已禁用' : '已启用')
  await load()
}

async function onDelete(user: UserPublic): Promise<void> {
  await deleteUser(user.id)
  message.success('已删除')
  await load()
}

// ── 重置密码 (仅管理员) ───────────────────────────────
const resetVisible = ref(false)
const resetSubmitting = ref(false)
const resetFormRef = ref<FormInst | null>(null)
const resetForm = reactive({
  id: 0,
  new_password: '',
  confirm_password: '',
})
const resetRules: FormRules = {
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '新密码长度至少 6 位', trigger: 'blur' },
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value) => value === resetForm.new_password,
      message: '两次输入的密码不一致',
      trigger: ['blur', 'input'],
    },
  ],
}

function openReset(user: UserPublic): void {
  resetForm.id = user.id
  resetForm.new_password = ''
  resetForm.confirm_password = ''
  resetVisible.value = true
}

async function onSaveReset(): Promise<void> {
  try {
    await resetFormRef.value?.validate()
  } catch {
    return
  }
  resetSubmitting.value = true
  try {
    await resetUserPassword(resetForm.id, {
      new_password: resetForm.new_password,
      confirm_password: resetForm.confirm_password,
    })
    message.success('密码已重置')
    resetVisible.value = false
  } finally {
    resetSubmitting.value = false
  }
}

onMounted(() => {
  load()
  loadRoles()
})
</script>

<template>
  <n-space vertical :size="16">
    <!-- 搜索栏 -->
    <n-space align="center" :size="8">
      <n-input
        v-model:value="keyword"
        placeholder="搜索用户名/邮箱"
        clearable
        style="width: 240px"
        @keyup.enter="onSearch"
      />
      <n-button type="primary" @click="onSearch">搜索</n-button>
    </n-space>

    <!-- 数据表格（首载微光骨架，翻页保留 loading） -->
    <transition name="motion-fade" mode="out-in">
      <div v-if="!firstLoaded" key="skeleton" class="skeleton-shimmer table-skeleton">
        <n-skeleton :width="'100%'" :height="34" :sharp="false" />
        <n-skeleton v-for="i in 5" :key="i" :width="'100%'" :height="42" :sharp="false" />
      </div>
      <n-data-table
        v-else
        key="table"
        remote
        :columns="columns"
        :data="items"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      />
    </transition>
  </n-space>

  <!-- 编辑弹窗 -->
  <n-modal v-model:show="editVisible" preset="card" title="编辑用户" style="width: 480px">
    <n-form label-placement="top">
      <n-form-item label="邮箱">
        <n-input v-model:value="editForm.email" placeholder="邮箱" />
      </n-form-item>
      <n-form-item label="角色">
        <n-select
          v-model:value="editForm.role_id"
          :options="roleOptions"
          clearable
          placeholder="选择角色"
        />
      </n-form-item>
    </n-form>
    <template #footer>
      <n-space justify="end">
        <n-button @click="editVisible = false">取消</n-button>
        <n-button type="primary" @click="onSaveEdit">保存</n-button>
      </n-space>
    </template>
  </n-modal>

  <!-- 重置密码弹窗 (仅管理员可见入口) -->
  <n-modal v-model:show="resetVisible" preset="card" title="重置密码" style="width: 480px">
    <n-form ref="resetFormRef" :model="resetForm" :rules="resetRules" label-placement="top">
      <n-form-item label="新密码" path="new_password">
        <n-input
          v-model:value="resetForm.new_password"
          type="password"
          show-password-on="click"
          placeholder="至少 6 位"
        />
      </n-form-item>
      <n-form-item label="确认新密码" path="confirm_password">
        <n-input
          v-model:value="resetForm.confirm_password"
          type="password"
          show-password-on="click"
          placeholder="请再次输入新密码"
          @keyup.enter="onSaveReset"
        />
      </n-form-item>
    </n-form>
    <template #footer>
      <n-space justify="end">
        <n-button @click="resetVisible = false">取消</n-button>
        <n-button type="primary" :loading="resetSubmitting" @click="onSaveReset">确认重置</n-button>
      </n-space>
    </template>
  </n-modal>
</template>
