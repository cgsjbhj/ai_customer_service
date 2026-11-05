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
  NModal,
  NPopconfirm,
  NSelect,
  NSkeleton,
  NSpace,
  NSwitch,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, FormInst, FormRules, SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  createImplementationGroup,
  deleteImplementationGroup,
  listImplementationGroups,
  updateImplementationGroup,
} from '@/api/modules/implementation-group'
import type { ImplementationGroupPublic } from '@/api/modules/implementation-group'
import { listStaff } from '@/api/modules/staff'

/**
 * 实施组管理（spec: implementation-group）：组 = 员工集合（可跨部门、一人可属多组），
 * 供实施/回访纪要归属判定；交互范式沿用部门管理页（搜索/分页/弹窗 CRUD）。
 */

// ── 状态 ──────────────────────────────────────────────
const items = ref<ImplementationGroupPublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')

// ── 成员候选（在职员工，跨部门多选） ────────────────────
const staffOptions = ref<SelectOption[]>([])
const loadingStaff = ref(false)

async function loadStaffOptions(): Promise<void> {
  loadingStaff.value = true
  try {
    // 在职员工量级有限（< 数百），分页拉全后前端过滤
    const collected: SelectOption[] = []
    let page = 1
    for (;;) {
      const res = await listStaff({ is_active: true, page, page_size: 100 })
      collected.push(
        ...res.items.map((s) => ({
          label: s.department_name ? `${s.name}（${s.department_name}）` : s.name,
          value: s.id,
        })),
      )
      if (collected.length >= res.total || page >= 20) break
      page += 1
    }
    staffOptions.value = collected
  } finally {
    loadingStaff.value = false
  }
}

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
  is_active: true,
  staff_ids: [] as number[],
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入实施组名称', trigger: ['blur', 'input'] }],
}

// ── 表格列 ────────────────────────────────────────────
function renderMembers(row: ImplementationGroupPublic): VNodeChild {
  if (!row.members?.length) return '-'
  return h(
    NSpace,
    { size: 4, wrap: true },
    {
      default: () =>
        row.members.map((m) =>
          h(NTag, { size: 'small', round: true, key: m.staff_id }, { default: () => m.staff_name || m.wx_user_id || '-' }),
        ),
    },
  )
}

function renderActions(row: ImplementationGroupPublic): VNodeChild {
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
            default: () => '确认删除该实施组？（不影响员工与部门数据）',
            trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
          },
        ),
      ],
    },
  )
}

const columns: DataTableColumns<ImplementationGroupPublic> = [
  { title: 'ID', key: 'id', width: 70 },
  { title: '组名', key: 'name', width: 180 },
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
  { title: '成员', key: 'members', render: renderMembers },
  { title: '成员数', key: 'member_count', width: 90, render: (row) => row.members?.length ?? 0 },
  { title: '创建时间', key: 'created_at', width: 180 },
  { title: '操作', key: 'actions', width: 150, render: renderActions },
]

// ── 数据加载 ──────────────────────────────────────────
async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listImplementationGroups({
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
  form.is_active = true
  form.staff_ids = []
  dialogVisible.value = true
}

function openEdit(row: ImplementationGroupPublic): void {
  form.id = row.id
  form.name = row.name
  form.is_active = row.is_active
  form.staff_ids = (row.members ?? []).map((m) => m.staff_id)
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
      await updateImplementationGroup({
        id: form.id,
        name: form.name,
        is_active: form.is_active,
        staff_ids: form.staff_ids, // 提交即全量替换
      })
    } else {
      await createImplementationGroup({
        name: form.name,
        is_active: form.is_active,
        staff_ids: form.staff_ids,
      })
    }
    message.success('已保存')
    dialogVisible.value = false
    await load(false)
  } finally {
    saving.value = false
  }
}

async function onDelete(row: ImplementationGroupPublic): Promise<void> {
  await deleteImplementationGroup(row.id)
  message.success('已删除')
  await load(false)
}

onMounted(() => {
  void load(true)
  void loadStaffOptions()
})
</script>

<template>
  <div class="implementation-group-view motion-stagger">
    <!-- 搜索区域 -->
    <n-card title="实施组管理" :bordered="false" class="search-card">
      <n-space align="center" justify="space-between">
        <n-space align="center" :size="12">
          <n-input
            v-model:value="keyword"
            placeholder="搜索组名"
            clearable
            style="width: 240px"
            @keyup.enter="onSearch"
          />
          <n-button type="primary" @click="onSearch">搜索</n-button>
        </n-space>
        <n-button type="primary" @click="openCreate">新增实施组</n-button>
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
      :title="form.id !== null ? '编辑实施组' : '新增实施组'"
      style="width: 560px"
      :mask-closable="false"
    >
      <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
        <n-form-item label="组名" path="name">
          <n-input v-model:value="form.name" placeholder="实施组名称（唯一）" />
        </n-form-item>
        <n-form-item label="成员（在职员工，可跨部门多选）" path="staff_ids">
          <n-select
            v-model:value="form.staff_ids"
            multiple
            filterable
            clearable
            :options="staffOptions"
            :loading="loadingStaff"
            placeholder="选择成员（保存时全量替换）"
            :max-tag-count="10"
          />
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
.implementation-group-view {
  padding: 16px;
}

.search-card {
  margin-bottom: 16px;
}

.table-card {
  padding: 0;
}
</style>
