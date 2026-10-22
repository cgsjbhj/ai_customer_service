<script setup lang="ts">
import { h, onMounted, reactive, ref } from 'vue'
import type { VNodeChild } from 'vue'
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSkeleton,
  NSpace,
} from 'naive-ui'
import type { DataTableColumns, FormInst, FormRules } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { createRole, deleteRole, listRoles, updateRole } from '@/api/modules/role'
import type { RolePublic } from '@/api/modules/role'

const items = ref<RolePublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')

const pagination = reactive({
  page: 1,
  pageSize: 10,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
})

const formRef = ref<FormInst | null>(null)
const dialogVisible = ref(false)
const form = reactive({
  id: null as number | null,
  name: '',
  code: '',
  description: '',
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入角色名称', trigger: ['blur', 'input'] }],
  code: [{ required: true, message: '请输入角色编码', trigger: ['blur', 'input'] }],
}

function renderActions(row: RolePublic): VNodeChild {
  return h(
    NSpace,
    { size: 8 },
    {
      default: () => [
        h(NButton, { size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
        h(
          NPopconfirm,
          { onPositiveClick: () => onDelete(row) },
          {
            default: () => '确认删除该角色？',
            trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
          },
        ),
      ],
    },
  )
}

const columns: DataTableColumns<RolePublic> = [
  { title: 'ID', key: 'id', width: 80 },
  { title: '名称', key: 'name' },
  { title: '编码', key: 'code' },
  { title: '描述', key: 'description', render: (row) => row.description ?? '-' },
  { title: '创建时间', key: 'created_at' },
  { title: '操作', key: 'actions', width: 160, render: renderActions },
]

async function load(): Promise<void> {
  loading.value = true
  try {
    const res = await listRoles({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
    })
    items.value = res
    // 后端分页 total 因响应拦截器仅解包 data 未透出 meta, 此处按当前页是否满载估算 itemCount
    pagination.itemCount =
      (pagination.page - 1) * pagination.pageSize +
      res.length +
      (res.length === pagination.pageSize ? pagination.pageSize : 0)
  } finally {
    loading.value = false
    firstLoaded.value = true
  }
}

function onSearch(): void {
  pagination.page = 1
  void load()
}

function onPageChange(page: number): void {
  pagination.page = page
  void load()
}

function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  pagination.page = 1
  void load()
}

function openCreate(): void {
  form.id = null
  form.name = ''
  form.code = ''
  form.description = ''
  dialogVisible.value = true
}

function openEdit(role: RolePublic): void {
  form.id = role.id
  form.name = role.name
  form.code = role.code
  form.description = role.description ?? ''
  dialogVisible.value = true
}

async function onSave(): Promise<void> {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  if (form.id !== null) {
    await updateRole(form.id, { name: form.name, description: form.description || null })
  } else {
    await createRole({ name: form.name, code: form.code, description: form.description || null })
  }
  message.success('已保存')
  dialogVisible.value = false
  await load()
}

async function onDelete(role: RolePublic): Promise<void> {
  await deleteRole(role.id)
  message.success('已删除')
  await load()
}

onMounted(() => {
  void load()
})
</script>

<template>
  <n-space vertical :size="16">
    <!-- 搜索栏 -->
    <n-space align="center" justify="space-between">
      <n-space align="center" :size="8">
        <n-input
          v-model:value="keyword"
          placeholder="搜索名称/编码"
          clearable
          style="width: 240px"
          @keyup.enter="onSearch"
        />
        <n-button type="primary" @click="onSearch">搜索</n-button>
      </n-space>
      <n-button type="primary" @click="openCreate">新增角色</n-button>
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

  <n-modal
    v-model:show="dialogVisible"
    preset="card"
    :title="form.id !== null ? '编辑角色' : '新增角色'"
    style="width: 480px"
  >
    <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
      <n-form-item label="名称" path="name">
        <n-input v-model:value="form.name" placeholder="角色名称" />
      </n-form-item>
      <n-form-item v-if="form.id === null" label="编码" path="code">
        <n-input v-model:value="form.code" placeholder="角色编码 (创建后不可改)" />
      </n-form-item>
      <n-form-item label="描述" path="description">
        <n-input v-model:value="form.description" type="textarea" placeholder="角色描述" />
      </n-form-item>
    </n-form>
    <template #footer>
      <n-space justify="end">
        <n-button @click="dialogVisible = false">取消</n-button>
        <n-button type="primary" @click="onSave">保存</n-button>
      </n-space>
    </template>
  </n-modal>
</template>
