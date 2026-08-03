<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import type { VNodeChild } from 'vue'
import {
  NButton,
  NCard,
  NDataTable,
  NInput,
  NSelect,
  NSpace,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { bindRoomOwner, listRooms, syncRooms } from '@/api/modules/room'
import type { RoomPublic } from '@/api/modules/room'
import { listStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'

// ── 状态 ──────────────────────────────────────────────
const items = ref<RoomPublic[]>([])
const staffList = ref<StaffPublic[]>([])
const loading = ref(false)
const syncing = ref(false)
const keyword = ref('')
const hasOwnerFilter = ref<'all' | 'bound' | 'unbound'>('all')
const hasOwnerOptions: SelectOption[] = [
  { label: '全部', value: 'all' },
  { label: '已绑定', value: 'bound' },
  { label: '未绑定', value: 'unbound' },
]

const staffOptions = computed<SelectOption[]>(
  () => staffList.value.map((s) => ({ label: `${s.name} (${s.wx_user_id})`, value: s.id })) as SelectOption[]
)
const staffIdMap = computed<Record<number, StaffPublic>>(() => {
  const m: Record<number, StaffPublic> = {}
  staffList.value.forEach((s) => { m[s.id] = s })
  return m
})

// ── 分页 ──────────────────────────────────────────────
const pagination = reactive({
  page: 1, pageSize: 20, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

// ── 表格内联绑定负责人 ────────────────────────────────
async function onOwnerChange(row: RoomPublic, staffId: number | null): Promise<void> {
  try {
    const updated = await bindRoomOwner({ roomid: row.roomid, owner_staff_id: staffId })
    Object.assign(row, updated)
    const name = staffId != null ? (staffIdMap.value[staffId]?.name ?? '已绑定') : '已清除'
    message.success(`${row.room_name || row.roomid}：${name}`)
  } catch {
    /* 错误已由拦截器弹窗 */
  }
}

function renderOwnerSelect(row: RoomPublic): VNodeChild {
  return h(NSelect, {
    value: row.owner_staff_id,
    options: staffOptions.value,
    placeholder: '选择负责人',
    filterable: true,
    clearable: true,
    size: 'small',
    style: 'width: 220px',
    onUpdateValue: (v: number | null) => { void onOwnerChange(row, v) },
  })
}

const columns = computed<DataTableColumns<RoomPublic>>(() => [
  { title: 'ID', key: 'id', width: 70 },
  { title: '群名', key: 'room_name', width: 180, ellipsis: { tooltip: true }, render: (r) => r.room_name ?? '-' },
  { title: '群 ID', key: 'roomid', width: 200, ellipsis: { tooltip: true } },
  {
    title: '负责人', key: 'owner_staff_id', width: 240,
    render: (r) => renderOwnerSelect(r),
  },
  {
    title: '状态', key: 'owner_status', width: 100,
    render: (r) => r.owner_staff_id
      ? h(NTag, { type: 'success', size: 'small', round: true }, { default: () => '已绑定' })
      : h(NTag, { type: 'default', size: 'small', round: true }, { default: () => '未绑定' }),
  },
])

// ── 数据加载 ──────────────────────────────────────────
async function loadStaff(): Promise<void> {
  const res = await listStaff({ page: 1, page_size: 100, is_active: true })
  staffList.value = res.items
}

async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listRooms({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
      has_owner: hasOwnerFilter.value === 'all' ? undefined : hasOwnerFilter.value === 'bound',
    })
    items.value = res.items
    pagination.itemCount = res.total
  } finally {
    loading.value = false
  }
}

function onSearch(): void { void load(true) }
function onPageChange(page: number): void { pagination.page = page; void load(false) }
function onPageSizeChange(size: number): void { pagination.pageSize = size; void load(true) }

async function onSync(): Promise<void> {
  syncing.value = true
  try {
    const res = await syncRooms()
    message.success(`同步完成，新增 ${res.inserted} 个群`)
    await load(true)
  } finally {
    syncing.value = false
  }
}

onMounted(() => {
  void loadStaff()
  void load(true)
})
</script>

<template>
  <div class="room-view">
    <n-card title="群绑定管理" :bordered="false" class="search-card">
      <n-space align="center" justify="space-between" wrap>
        <n-space align="center" :size="12" wrap>
          <n-input v-model:value="keyword" placeholder="搜索群名/群 ID" clearable style="width: 240px" @keyup.enter="onSearch" />
          <n-select
            v-model:value="hasOwnerFilter"
            :options="hasOwnerOptions"
            style="width: 130px"
            @update:value="onSearch"
          />
          <n-button type="primary" @click="onSearch">搜索</n-button>
        </n-space>
        <n-button type="primary" ghost :loading="syncing" @click="onSync">从聊天记录同步群</n-button>
      </n-space>
      <div class="hint">
        说明：每行用下拉框选择负责人后自动保存。绑定后，该群的客户提问只考核负责人的回复时效（机器人/其他员工回复被忽略）。
      </div>
    </n-card>

    <n-card :bordered="false" class="table-card">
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
.room-view { padding: 16px; }
.search-card { margin-bottom: 16px; }
.table-card { padding: 0; }
.hint { margin-top: 10px; font-size: 12px; color: #9ca3af; }
</style>
