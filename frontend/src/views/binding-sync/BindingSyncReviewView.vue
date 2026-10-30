<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NCard,
  NDataTable,
  NPopconfirm,
  NSelect,
  NSpace,
  NTag,
  NText,
} from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { decideProposal, getBindingSyncStatus, listProposals } from '@/api/modules/binding-sync'
import { listStaff } from '@/api/modules/staff'
import type { ProposalItem } from '@/api/modules/binding-sync'

// 绑定变更审核页（spec: binding-sync「审核应用」）：待审提案列表，同意即应用绑定替换。
// 动效：卡片级联入场（motion-stagger）；状态标签区分 待审/已同意/已拒绝。

const items = ref<ProposalItem[]>([])
const loading = ref(false)
const statusFilter = ref<'pending' | 'approved' | 'rejected' | ''>('pending')
const statusOptions: SelectOption[] = [
  { label: '待审', value: 'pending' },
  { label: '已同意', value: 'approved' },
  { label: '已拒绝', value: 'rejected' },
  { label: '全部', value: '' },
]
const pendingCount = ref(0)
// wx_user_id → 姓名映射（多人绑定以姓名标签竖排展示, 免横向溢出）
const staffNameByWx = ref<Record<string, string>>({})

const pagination = reactive({
  page: 1, pageSize: 20, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

const columns = computed<DataTableColumns<ProposalItem>>(() => [
  { title: '群名（新）', key: 'new_room_name', width: 240, ellipsis: { tooltip: true }, render: (r) => r.new_room_name || r.roomid },
  { title: '旧名', key: 'old_room_name', width: 200, ellipsis: { tooltip: true }, render: (r) => r.old_room_name ?? '-' },
  { title: '现绑定', key: 'current', width: 130, render: (r) => renderBindingCell(r.current_binding, 'default') },
  {
    title: '推断绑定',
    key: 'inferred',
    width: 130,
    render: (r) => renderBindingCell(r.inferred_binding, 'success'),
  },
  { title: '依据', key: 'rule_desc', width: 130 },
  { title: '状态', key: 'status', width: 90, render: (r) => h(NTag, { type: r.status === 'pending' ? 'warning' : r.status === 'approved' ? 'success' : 'default', size: 'small', round: true }, { default: () => ({ pending: '待审', approved: '已同意', rejected: '已拒绝' })[r.status] || r.status }) },
  {
    title: '操作',
    key: 'actions',
    width: 150,
    render: (r) =>
      r.status === 'pending'
        ? h(NSpace, { size: 8 }, {
            default: () => [
              h(NPopconfirm, { onPositiveClick: () => onDecide(r, 'approve') }, { default: () => '同意即在系统中更新该群绑定关系，确认？', trigger: () => h(NButton, { type: 'primary', size: 'small' }, { default: () => '同意' }) }),
              h(NPopconfirm, { onPositiveClick: () => onDecide(r, 'reject') }, { default: () => '拒绝该提案？', trigger: () => h(NButton, { size: 'small', quaternary: true, type: 'error' }, { default: () => '拒绝' }) }),
            ],
          })
        : h(NText, { depth: 3 }, { default: () => `由 ${r.decided_by ?? '-'}` }),
  },
])

async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listProposals({
      status: statusFilter.value || undefined,
      page: pagination.page,
      page_size: pagination.pageSize,
    })
    items.value = res.items
    pagination.itemCount = res.total
    if (statusFilter.value === 'pending') pendingCount.value = res.total
  } finally {
    loading.value = false
  }
}

async function loadStaffNames(): Promise<void> {
  const res = await listStaff({ page: 1, page_size: 1000, is_active: true })
  const map: Record<string, string> = {}
  res.items.forEach((st) => {
    map[st.wx_user_id] = st.name
  })
  staffNameByWx.value = map
}

function renderBindingCell(jsonStr: string, tagType: 'default' | 'success') {
  let list: string[] = []
  try {
    list = JSON.parse(jsonStr) as string[]
  } catch {
    list = []
  }
  if (!list.length) {
    return h('span', { class: 'binding-empty' }, '（无绑定）')
  }
  return h(
    'div',
    { class: 'binding-tags' },
    list.map((wx) =>
      h(NTag, { type: tagType, size: 'small', round: true, key: wx }, { default: () => staffNameByWx.value[wx] || wx }),
    ),
  )
}

async function refreshStatus(): Promise<void> {
  const s = await getBindingSyncStatus()
  pendingCount.value = s.pending_count
}

async function onDecide(row: ProposalItem, action: 'approve' | 'reject'): Promise<void> {
  await decideProposal(row.id, action)
  message.success(action === 'approve' ? '已同意并更新绑定' : '已拒绝')
  await Promise.all([load(false), refreshStatus()])
}

function onFilterChange(): void {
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

onMounted(() => {
  void load(true)
  void refreshStatus()
  void loadStaffNames()
})
</script>

<template>
  <div class="sync-review-view motion-stagger">
    <n-card :bordered="false" class="table-card">
      <template #header>
        <n-space align="center" :size="12">
          <span>绑定变更审核</span>
          <n-tag :type="pendingCount > 0 ? 'warning' : 'success'" size="small" round>
            待审 {{ pendingCount }}
          </n-tag>
        </n-space>
      </template>
      <template #header-extra>
        <n-select v-model:value="statusFilter" :options="statusOptions" style="width: 110px" @update:value="onFilterChange" />
      </template>
      <n-data-table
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
    </n-card>
  </div>
</template>

<style scoped>
.sync-review-view {
  padding: 16px;
}
.table-card {
  padding: 0;
}

.binding-tags {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 2px 0;
}

.binding-empty {
  color: #9ca3af;
  font-size: 12px;
}
</style>
