<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import type { VNodeChild } from 'vue'
import {
  NButton,
  NCard,
  NDataTable,
  NDatePicker,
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
import { listDepartments } from '@/api/modules/department'
import type { DepartmentPublic } from '@/api/modules/department'
import { createStaff, deleteStaff, listStaff, syncStaffDirectory, updateStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'

// ── 状态 ──────────────────────────────────────────────
const items = ref<StaffPublic[]>([])
const departments = ref<DepartmentPublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')
const departmentFilter = ref<number | null>(null)

const departmentOptions = computed<SelectOption[]>(
  () => departments.value.map((d) => ({ label: d.name, value: d.id })) as SelectOption[],
)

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
  wx_user_id: '',
  name: '',
  department_id: null as number | null,
  is_active: true,
  employee_no: '',
  joined_at: null as number | null,
  remark: '',
})

const rules: FormRules = {
  wx_user_id: [{ required: true, message: '请输入企微 userid', trigger: ['blur', 'input'] }],
  name: [{ required: true, message: '请输入员工姓名', trigger: ['blur', 'input'] }],
}

// ── 表格列 ────────────────────────────────────────────
function renderActions(row: StaffPublic): VNodeChild {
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
            default: () => '确认删除该员工？（历史报告数据保留）',
            trigger: () => h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
          },
        ),
      ],
    },
  )
}

const columns: DataTableColumns<StaffPublic> = [
  { title: 'ID', key: 'id', width: 70 },
  { title: '企微 userid', key: 'wx_user_id', width: 180, ellipsis: { tooltip: true } },
  { title: '姓名', key: 'name', width: 120 },
  { title: '部门', key: 'department_name', width: 140, render: (row) => row.department_name ?? '-' },
  { title: '工号', key: 'employee_no', width: 110, render: (row) => row.employee_no ?? '-' },
  {
    title: '状态',
    key: 'is_active',
    width: 90,
    render: (row) =>
      h(
        NTag,
        { type: row.is_active ? 'success' : 'default', size: 'small', round: true },
        { default: () => (row.is_active ? '在职' : '离职') },
      ),
  },
  { title: '操作', key: 'actions', width: 150, render: renderActions },
]

// ── 数据加载 ──────────────────────────────────────────
async function loadDepartments(): Promise<void> {
  const res = await listDepartments({ page: 1, page_size: 100, is_active: true })
  departments.value = res.items
}

async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listStaff({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
      department_id: departmentFilter.value ?? undefined,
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
  form.wx_user_id = ''
  form.name = ''
  form.department_id = null
  form.is_active = true
  form.employee_no = ''
  form.joined_at = null
  form.remark = ''
  dialogVisible.value = true
}

function openEdit(row: StaffPublic): void {
  form.id = row.id
  form.wx_user_id = row.wx_user_id
  form.name = row.name
  form.department_id = row.department_id
  form.is_active = row.is_active
  form.employee_no = row.employee_no ?? ''
  form.joined_at = row.joined_at ? new Date(row.joined_at).getTime() : null
  form.remark = row.remark ?? ''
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
    const joinedIso = form.joined_at ? new Date(form.joined_at).toISOString().slice(0, 10) : null
    if (form.id !== null) {
      await updateStaff({
        id: form.id,
        wx_user_id: form.wx_user_id,
        name: form.name,
        department_id: form.department_id,
        is_active: form.is_active,
        employee_no: form.employee_no || null,
        joined_at: joinedIso,
        remark: form.remark || null,
      })
    } else {
      await createStaff({
        wx_user_id: form.wx_user_id,
        name: form.name,
        department_id: form.department_id,
        is_active: form.is_active,
        employee_no: form.employee_no || null,
        joined_at: joinedIso,
        remark: form.remark || null,
      })
    }
    message.success('已保存')
    dialogVisible.value = false
    await load(false)
  } finally {
    saving.value = false
  }
}

const dirSyncing = ref(false)

async function onSyncDirectory(): Promise<void> {
  dirSyncing.value = true
  try {
    const res = await syncStaffDirectory()
    const suffix = res.added_sample.length ? `（新增如 ${res.added_sample[0]}）` : ''
    message.success(
      `同步完成：通讯录 ${res.directory_total} 人，新增注册 ${res.added} 人${suffix}，标记离职 ${res.deactivated} 人，现有员工 ${res.staff_total} 人`,
    )
    await load(false)
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    dirSyncing.value = false
  }
}

async function onDelete(row: StaffPublic): Promise<void> {
  await deleteStaff(row.id)
  message.success('已删除')
  await load(false)
}

onMounted(() => {
  void loadDepartments()
  void load(true)
})
</script>

<template>
  <div class="staff-view motion-stagger">
    <!-- 搜索区域 -->
    <n-card title="员工管理" :bordered="false" class="search-card">
      <n-space align="center" justify="space-between" wrap>
        <n-space align="center" :size="12" wrap>
          <n-input
            v-model:value="keyword"
            placeholder="搜索姓名/工号/企微 userid"
            clearable
            style="width: 260px"
            @keyup.enter="onSearch"
          />
          <n-select
            v-model:value="departmentFilter"
            :options="departmentOptions"
            placeholder="按部门过滤"
            clearable
            style="width: 180px"
            @update:value="onSearch"
          />
          <n-button type="primary" @click="onSearch">搜索</n-button>
        </n-space>
        <n-space align="center" :size="8">
          <n-button ghost :loading="dirSyncing" @click="onSyncDirectory">一键同步通讯录</n-button>
          <n-button type="primary" @click="openCreate">新增员工</n-button>
        </n-space>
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
      :title="form.id !== null ? '编辑员工' : '新增员工'"
      style="width: 560px"
      :mask-closable="false"
    >
      <n-form ref="formRef" :model="form" :rules="rules" label-placement="top">
        <n-form-item label="企微 userid" path="wx_user_id">
          <n-input v-model:value="form.wx_user_id" placeholder="企微 userid（唯一，关联聊天记录发言人）" />
        </n-form-item>
        <n-form-item label="姓名" path="name">
          <n-input v-model:value="form.name" placeholder="员工姓名" />
        </n-form-item>
        <n-form-item label="所属部门" path="department_id">
          <n-select
            v-model:value="form.department_id"
            :options="departmentOptions"
            placeholder="选择部门（可选）"
            clearable
          />
        </n-form-item>
        <n-form-item label="工号" path="employee_no">
          <n-input v-model:value="form.employee_no" placeholder="工号（可选）" />
        </n-form-item>
        <n-form-item label="入职日期" path="joined_at">
          <n-date-picker v-model:value="form.joined_at" type="date" clearable style="width: 100%" />
        </n-form-item>
        <n-form-item label="在职" path="is_active">
          <n-switch v-model:value="form.is_active" />
        </n-form-item>
        <n-form-item label="备注" path="remark">
          <n-input v-model:value="form.remark" type="textarea" placeholder="备注（可选）" />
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
.staff-view {
  padding: 16px;
}

.search-card {
  margin-bottom: 16px;
}

.table-card {
  padding: 0;
}
</style>
