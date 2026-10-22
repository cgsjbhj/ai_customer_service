<script setup lang="ts">
import { h, onMounted, reactive, ref } from 'vue'
import type { VNodeChild } from 'vue'
import {
  NButton,
  NCard,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NPopconfirm,
  NSkeleton,
  NSpace,
  NSwitch,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, FormInst, FormRules } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  createDepartment,
  deleteDepartment,
  listDepartments,
  updateDepartment,
} from '@/api/modules/department'
import type { DepartmentPublic } from '@/api/modules/department'

// ── 状态 ──────────────────────────────────────────────
const items = ref<DepartmentPublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')

// ── 分页 ──────────────────────────────────────────────
const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
})

// ── 编辑对话框 ────────────────────────────────────────
const formRef = ref<FormInst | null>(null)
const dialogVisible = ref(false)
const saving = ref(false)
const form = reactive({
  id: null as number | null,
  name: '',
  code: '',
  sort_order: 0,
  is_active: true,
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入部门名称', trigger: ['blur', 'input'] }],
}

// ── 表格列 ────────────────────────────────────────────
function renderActions(row: DepartmentPublic): VNodeChild {
  return h(
    NSpace,
    { size: 6 },
    {
      default: () => [
        h(NButton, { size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
        h(
          NPopconfirm,
          { onPositiveClick: () => onDelete(row) },
          {
            default: () => '确认删除该部门？（若部门下仍有员工绑定将被拒绝）',
            trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
          },
        ),
      ],
    },
  )
}

const columns: DataTableColumns<DepartmentPublic> = [
  { title: 'ID', key: 'id', width: 70 },
  { title: '名称', key: 'name', width: 160 },
  { title: '代码', key: 'code', width: 120, render: (row) => row.code ?? '-' },
  { title: '排序', key: 'sort_order', width: 80 },
  {
    title: '状态',
    key: 'is_active',
    width: 90,
    render: (row) =>
      h(
        NTag,
        { type: row.is_active ? 'success' : 'default', size: 'small', round: true },
        { default: () => (row.is_active ? '启用' : '停用') },
      ),
  },
  { title: '创建时间', key: 'created_at', width: 180 },
  { title: '操作', key: 'actions', width: 150, render: renderActions },
]

// ── 数据加载 ──────────────────────────────────────────
async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listDepartments({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
    })
    items.value = res.items
    pagination.itemCount = res.total
  } finally {
    loading.value = false
    firstLoaded.value = true
  }
}

function onSearch(): void {
  void load(true)
}

function onPageChange(page: number): void {
  pagination.page = page
  void load(false)
}

function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  void load(true)
}

// ── 新增 / 编辑 ───────────────────────────────────────
function openCreate(): void {
  form.id = null
  form.name = ''
  form.code = ''
  form.sort_order = 0
  form.is_active = true
  dialogVisible.value = true
}

function openEdit(row: DepartmentPublic): void {
  form.id = row.id
  form.name = row.name
  form.code = row.code ?? ''
  form.sort_order = row.sort_order
  form.is_active = row.is_active
  dialogVisible.value = true
}

async function onSave(): Promise<void> {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    if (form.id !== null) {
      await updateDepartment({
        id: form.id,
        name: form.name,
        code: form.code || null,
        sort_order: form.sort_order,
        is_active: form.is_active,
      })
    } else {
      await createDepartment({
        name: form.name,
        code: form.code || null,
        sort_order: form.sort_order,
        is_active: form.is_active,
      })
    }
    message.success('已保存')
    dialogVisible.value = false
    await load(false)
  } finally {
    saving.value = false
  }
}

async function onDelete(row: DepartmentPublic): Promise<void> {
  await deleteDepartment(row.id)
  message.success('已删除')
  await load(false)
}

onMounted(() => {
  void load(true)
})
</script>

<template>
  <div class="department-view motion-stagger">
    <!-- 搜索区域 -->
    <n-card title="部门管理" :bordered="false" class="search-card">
      <n-space align="center" justify="space-between">
        <n-space align="center" :size="12">
          <n-input
            v-model:value="keyword"
            placeholder="搜索名称/代码"
            clearable
            style="width: 240px"
            @keyup.enter="onSearch"
          />
          <n-button type="primary" @click="onSearch">搜索</n-button>
        </n-space>
        <n-button type="primary" @click="openCreate">新增部门</n-button>
      </n-space>
    </n-card>

    <!-- 表格（首载微光骨架，翻页保留 loading） -->
    <n-card :bordered="false" class="table-card">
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
          :single-line="false"
          :max-height="600"
          size="small"
          @update:page="onPageChange"
          @update:page-size="onPageSizeChange"
        />
      </transition>
    </n-card>

    <!-- 新增 / 编辑对话框 -->
    <n-modal
      v-model:show="dialogVisible"
      preset="card"
      :title="form.id !== null ? '编辑部门' : '新增部门'"
      style="width: 480px"
      :mask-closable="false"
    >
      <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
        <n-form-item label="名称" path="name">
          <n-input v-model:value="form.name" placeholder="部门名称（唯一）" />
        </n-form-item>
        <n-form-item label="代码" path="code">
          <n-input v-model:value="form.code" placeholder="部门代码（可选）" />
        </n-form-item>
        <n-form-item label="排序" path="sort_order">
          <n-input-number v-model:value="form.sort_order" :min="0" style="width: 100%" />
        </n-form-item>
        <n-form-item label="启用" path="is_active">
          <n-switch v-model:value="form.is_active" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="dialogVisible = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="onSave">保存</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.department-view {
  padding: 16px;
}

.search-card {
  margin-bottom: 16px;
}

.table-card {
  padding: 0;
}
</style>
