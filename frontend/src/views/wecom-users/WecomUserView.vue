<script setup lang="ts">
import { h, onMounted, reactive, ref } from 'vue'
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
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { deleteWecomUser, listWecomUsers, updateWecomUser } from '@/api/modules/wecom-user'
import type { WecomUserItem } from '@/api/modules/wecom-user'
import PageLayout from '@/components/common/PageLayout.vue'

// ── 状态 ──────────────────────────────────────────────
const items = ref<WecomUserItem[]>([])
const loading = ref(false)
const firstLoaded = ref(false)

// ── 搜索条件 ──────────────────────────────────────────
const searchForm = reactive({
  user_type: null as number | null,
  name: '',
})

// ── 用户类型选项 ──────────────────────────────────────
const userTypeOptions = [
  { label: '机器人', value: 1 },
  { label: '员工', value: 2 },
  { label: '客户', value: 3 },
  { label: '未知', value: 4 },
]

// ── 用户类型 Tag 渲染映射 ─────────────────────────────
const userTypeTagMap: Record<
  number,
  { label: string; type: 'warning' | 'info' | 'success' | 'default' }
> = {
  1: { label: '机器人', type: 'warning' },
  2: { label: '员工', type: 'info' },
  3: { label: '客户', type: 'success' },
  4: { label: '未知', type: 'default' },
}

// ── 传统分页 ──────────────────────────────────────────
const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
})

// ── 编辑对话框 ────────────────────────────────────────
const editVisible = ref(false)
const editSubmitting = ref(false)
const editForm = reactive({
  id: 0,
  user_type: null as number | null,
  name: '',
  group_id: null as number | null,
})

// ── 辅助函数 ──────────────────────────────────────────
function formatTime(ms: number): string {
  if (!ms) return '-'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function renderUserType(type: number) {
  const item = userTypeTagMap[type] ?? { label: '未知', type: 'default' as const }
  return h(NTag, { type: item.type, size: 'small' }, { default: () => item.label })
}

// ── 表格列 ────────────────────────────────────────────
const columns: DataTableColumns<WecomUserItem> = [
  { title: 'ID', key: 'id', width: 70 },
  { title: '微信用户 ID', key: 'wx_user_id', width: 180, ellipsis: { tooltip: true } },
  {
    title: '用户类型',
    key: 'user_type',
    width: 90,
    render: (row) => renderUserType(row.user_type),
  },
  { title: '名称', key: 'name', width: 120 },
  { title: '群名称', key: 'group_name', width: 160, ellipsis: { tooltip: true } },
  { title: '租户 ID', key: 'group_id', width: 80 },
  {
    title: '加入时间',
    key: 'join_time',
    width: 170,
    render: (row) => formatTime(row.join_time),
  },
  {
    title: '操作',
    key: 'actions',
    width: 140,
    render: (row) => {
      return h(
        NSpace,
        { size: 6 },
        {
          default: () => [
            h(NButton, { size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
            h(
              NPopconfirm,
              {
                onPositiveClick: () => onDelete(row),
              },
              {
                default: () => '确认删除该外部用户？',
                trigger: () =>
                  h(NButton, { size: 'small', type: 'error' }, { default: () => '删除' }),
              },
            ),
          ],
        },
      )
    },
  },
]

// ── 数据加载 ──────────────────────────────────────────
async function load(reset = false): Promise<void> {
  if (reset) {
    pagination.page = 1
  }
  loading.value = true
  try {
    const resp = await listWecomUsers({
      page: pagination.page,
      page_size: pagination.pageSize,
      user_type: searchForm.user_type ?? undefined,
      name: searchForm.name || undefined,
    })
    items.value = resp.items
    pagination.itemCount = resp.total
  } finally {
    loading.value = false
    firstLoaded.value = true
  }
}

function onSearch(): void {
  load(true)
}

function onPageChange(page: number): void {
  pagination.page = page
  load(false)
}

function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  load(true)
}

// ── 编辑 ──────────────────────────────────────────────
function openEdit(row: WecomUserItem): void {
  editForm.id = row.id
  editForm.user_type = row.user_type
  editForm.name = row.name
  editForm.group_id = row.group_id
  editVisible.value = true
}

async function onEditSubmit(): Promise<void> {
  editSubmitting.value = true
  try {
    await updateWecomUser({
      id: editForm.id,
      user_type: editForm.user_type ?? undefined,
      name: editForm.name || undefined,
      group_id: editForm.group_id ?? undefined,
    })
    message.success('编辑成功')
    editVisible.value = false
    load(false)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '编辑失败')
  } finally {
    editSubmitting.value = false
  }
}

// ── 删除 ──────────────────────────────────────────────
async function onDelete(row: WecomUserItem): Promise<void> {
  try {
    await deleteWecomUser({ id: row.id })
    message.success('删除成功')
    load(true)
  } catch (e: any) {
    message.error(e?.response?.data?.msg || '删除失败')
  }
}

// ── 初始化 ────────────────────────────────────────────
onMounted(() => {
  load(true)
})
</script>

<template>
  <div class="wecom-user-view">
    <PageLayout>
      <template #header>
        <n-card title="外部用户" :bordered="false" class="search-card">
          <n-space align="center" :size="12">
            <n-select
              v-model:value="searchForm.user_type"
              :options="userTypeOptions"
              placeholder="用户类型"
              clearable
              style="width: 160px"
              @update:value="onSearch"
            />
            <n-input
              v-model:value="searchForm.name"
              placeholder="用户名称"
              clearable
              style="width: 200px"
              @keyup.enter="onSearch"
            />
            <n-button type="primary" @click="onSearch">搜索</n-button>
          </n-space>
        </n-card>
      </template>

      <n-card
        :bordered="false"
        class="table-card"
        content-style="flex: 1; min-height: 0; display: flex; flex-direction: column;"
      >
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
            :flex-height="true"
            style="flex: 1; min-height: 0"
            size="small"
            @update:page="onPageChange"
            @update:page-size="onPageSizeChange"
          />
        </transition>
      </n-card>
    </PageLayout>

    <!-- 编辑对话框 -->
    <n-modal
      v-model:show="editVisible"
      title="编辑外部用户"
      preset="card"
      style="width: 480px"
      :mask-closable="false"
    >
      <n-form label-placement="top">
        <n-form-item label="用户类型">
          <n-select
            v-model:value="editForm.user_type"
            :options="userTypeOptions"
            placeholder="选择用户类型"
          />
        </n-form-item>
        <n-form-item label="用户名称">
          <n-input v-model:value="editForm.name" placeholder="请输入用户名称" />
        </n-form-item>
        <n-form-item label="租户 ID">
          <n-input-number
            v-model:value="editForm.group_id"
            :min="0"
            placeholder="租户编号"
            style="width: 100%"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="editVisible = false">取消</n-button>
          <n-button type="primary" :loading="editSubmitting" @click="onEditSubmit">保存</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.search-card {
  margin-bottom: 16px;
}

.table-card {
  flex: 1;
  min-height: 0;
}
</style>
