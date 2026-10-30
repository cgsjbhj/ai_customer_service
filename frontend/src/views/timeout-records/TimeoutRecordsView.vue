<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { NButton, NCard, NDataTable, NInput, NSelect, NSpace, NTag } from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { listTimeoutEvents } from '@/api/modules/reply-timeout'
import type { TimeoutEventItem } from '@/api/modules/reply-timeout'
import { listStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'

// 超时记录页（spec: reply-timeout-rules「超时事件记录」）：筛选 + 状态标签 + 分页。
// 动效：motion-stagger 级联入场。

const items = ref<TimeoutEventItem[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const keyword = ref('')
const staffFilter = ref<string | undefined>(undefined)
const statusFilter = ref<string | undefined>(undefined)
const staffList = ref<StaffPublic[]>([])

const staffOptions = computed<SelectOption[]>(
  () => staffList.value.map((s) => ({ label: `${s.name} (${s.wx_user_id})`, value: s.wx_user_id })) as SelectOption[],
)
const statusOptions: SelectOption[] = [
  { label: '全部', value: '' },
  { label: '未回复', value: 'pending_reply' },
  { label: '已回复', value: 'replied' },
]

const pagination = reactive({
  page: 1, pageSize: 20, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

const columns = computed<DataTableColumns<TimeoutEventItem>>(() => [
  { title: '群名', key: 'room_name', width: 220, ellipsis: { tooltip: true }, render: (r) => r.room_name || r.roomid },
  { title: '问题摘要', key: 'excerpt', width: 200, ellipsis: { tooltip: true }, render: (r) => r.excerpt ?? '-' },
  {
    title: '负责人',
    key: 'staff_name',
    width: 110,
    render: (r) => h(NTag, { type: 'info', size: 'small', round: true }, { default: () => r.staff_name || r.staff_wx_id }),
  },
  { title: '规则', key: 'rule_name', width: 130, render: (r) => `${r.rule_name}（${Math.round(r.threshold_seconds / 60)}分钟）` },
  { title: '提醒时间', key: 'reminded_at', width: 160, render: (r) => (r.reminded_at || '').replace('T', ' ').slice(0, 19) },
  {
    title: '状态',
    key: 'status',
    width: 100,
    render: (r) =>
      h(
        NTag,
        { type: r.status === 'replied' ? 'success' : 'warning', size: 'small', round: true },
        { default: () => (r.status === 'replied' ? '已回复' : '未回复') },
      ),
  },
  {
    title: '回复时间',
    key: 'replied_at',
    width: 160,
    render: (r) => (r.replied_at || '').replace('T', ' ').slice(0, 19) || '-',
  },
])

async function loadStaff(): Promise<void> {
  const res = await listStaff({ page: 1, page_size: 1000, is_active: true })
  staffList.value = res.items
}

async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listTimeoutEvents({
      keyword: keyword.value || undefined,
      staff_wx_id: staffFilter.value ?? undefined,
      status: statusFilter.value ?? undefined,
      page: pagination.page,
      page_size: pagination.pageSize,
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

onMounted(() => {
  void loadStaff()
  void load(true)
})
</script>

<template>
  <div class="timeout-records-view motion-stagger">
    <n-card title="超时记录" :bordered="false" class="table-card">
      <template #header-extra>
        <n-space align="center" :size="8">
          <n-input v-model:value="keyword" placeholder="群名/摘要" clearable style="width: 180px" @keyup.enter="onSearch" />
          <n-select
            v-model:value="staffFilter"
            :options="staffOptions"
            filterable
            clearable
            placeholder="负责人"
            style="width: 160px"
            @update:value="onSearch"
          />
          <n-select v-model:value="statusFilter" :options="statusOptions" placeholder="状态" style="width: 110px" @update:value="onSearch" />
          <n-button type="primary" ghost @click="onSearch">搜索</n-button>
        </n-space>
      </template>
      <transition name="motion-fade" mode="out-in">
        <div v-if="!firstLoaded" class="skeleton-shimmer table-skeleton">
          <n-skeleton :width="'100%'" :height="34" :sharp="false" />
          <n-skeleton v-for="i in 6" :key="i" :width="'100%'" :height="42" :sharp="false" />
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
  </div>
</template>

<style scoped>
.timeout-records-view {
  padding: 16px;
}

.table-card {
  padding: 0;
}

.table-skeleton {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
</style>
