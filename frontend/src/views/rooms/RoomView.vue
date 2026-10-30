<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NCard,
  NDataTable,
  NInput,
  NSelect,
  NSkeleton,
  NSpace,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { exportRooms, importRoomBindings, listRooms, syncRooms } from '@/api/modules/room'
import type { RoomPublic } from '@/api/modules/room'
import { listStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'
import { listDepartments } from '@/api/modules/department'
import type { DepartmentPublic } from '@/api/modules/department'
import RoomBindingsDrawer from '@/components/common/RoomBindingsDrawer.vue'

// ── 状态 ──────────────────────────────────────────────
const items = ref<RoomPublic[]>([])
const staffList = ref<StaffPublic[]>([])
const departmentList = ref<DepartmentPublic[]>([])
const loading = ref(false)
const firstLoaded = ref(false)
const syncing = ref(false)
const keyword = ref('')
const hasOwnerFilter = ref<'all' | 'bound' | 'unbound'>('all')
const hasOwnerOptions: SelectOption[] = [
  { label: '全部', value: 'all' },
  { label: '已绑定', value: 'bound' },
  { label: '未绑定', value: 'unbound' },
]

const departmentOptions = computed<SelectOption[]>(
  () => departmentList.value.map((d) => ({ label: d.name, value: d.id })) as SelectOption[]
)

// ── 绑定编辑抽屉（员工/部门混合多选，全量替换保存）───────
const drawerShow = ref(false)
const drawerRoom = ref<RoomPublic | null>(null)

function openBindingsDrawer(row: RoomPublic): void {
  drawerRoom.value = row
  drawerShow.value = true
}

function onDrawerSaved(): void {
  void load(false)
}

// ── 分页 ──────────────────────────────────────────────
const pagination = reactive({
  page: 1, pageSize: 20, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

// ── 表格列（绑定关系经抽屉管理）────────────────────────
const columns = computed<DataTableColumns<RoomPublic>>(() => [
  { title: 'ID', key: 'id', width: 70 },
  { title: '群名', key: 'room_name', width: 180, ellipsis: { tooltip: true }, render: (r) => r.room_name ?? '-' },
  { title: '群 ID', key: 'roomid', width: 200, ellipsis: { tooltip: true } },
  {
    title: '绑定关系',
    key: 'bindings',
    width: 260,
    render: (r) =>
      h('div', { class: 'binding-cell' }, [
        r.owner_name
          ? h(NTag, { type: 'info', size: 'small', round: true }, { default: () => r.owner_name })
          : h('span', { class: 'binding-cell-placeholder' }, '点击右侧管理绑定'),
      ]),
  },
  {
    title: '状态',
    key: 'owner_status',
    width: 100,
    render: (r) =>
      r.owner_staff_id
        ? h(NTag, { type: 'success', size: 'small', round: true }, { default: () => '已绑定' })
        : h(NTag, { type: 'default', size: 'small', round: true }, { default: () => '未绑定' }),
  },
  {
    title: '操作',
    key: 'actions',
    width: 110,
    render: (r) =>
      h(
        NButton,
        { text: true, type: 'primary', size: 'small', onClick: () => openBindingsDrawer(r) },
        { default: () => '管理绑定' },
      ),
  },
])

// ── 数据加载 ──────────────────────────────────────────
async function loadStaff(): Promise<void> {
  const res = await listStaff({ page: 1, page_size: 1000, is_active: true })
  staffList.value = res.items
}

async function loadDepartments(): Promise<void> {
  // page_size 上限 100（后端 DepartmentListRequest le=100）；此前传 200 触发 422，部门下拉一直为空
  const res = await listDepartments({ page: 1, page_size: 100 })
  departmentList.value = res.items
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
    firstLoaded.value = true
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

// ── 导出 Excel / 导入批量绑定 ─────────────────────────
const exporting = ref(false)
const importing = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

function downloadBlob(contentBase64: string, filename: string): void {
  const bin = atob(contentBase64)
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = filename
  document.body.appendChild(a); a.click(); document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

async function onExport(): Promise<void> {
  exporting.value = true
  try {
    const res = await exportRooms()
    downloadBlob(res.content_base64, res.filename)
    message.success('已开始下载')
  } finally {
    exporting.value = false
  }
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const s = String(reader.result || '')
      resolve(s.includes(',') ? s.slice(s.indexOf(',') + 1) : s)
    }
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

function pickImport(): void {
  fileInput.value?.click()
}

async function onImportFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  importing.value = true
  try {
    const res = await importRoomBindings(await readAsBase64(file))
    const unknown = res.unknown_roomids.length + res.unknown_staff_ids.length
    const suffix = unknown
      ? `；未知群 ${res.unknown_roomids.length}、未知员工 ${res.unknown_staff_ids.length}（请核对后重导）`
      : ''
    message.success(
      `导入完成：共 ${res.total_rows} 行，改名 ${res.renamed}，绑定 ${res.bound}，清除 ${res.cleared}${suffix}`
    )
    await load(true)
  } finally {
    importing.value = false
  }
}

onMounted(() => {
  void loadStaff()
  void loadDepartments()
  void load(true)
})
</script>

<template>
  <div class="room-view motion-stagger">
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
        <n-space align="center" :size="8">
          <n-button ghost :loading="exporting" @click="onExport">导出 Excel</n-button>
          <n-button ghost :loading="importing" @click="pickImport">导入批量绑定</n-button>
          <n-button type="primary" ghost :loading="syncing" @click="onSync">从聊天记录同步群</n-button>
        </n-space>
      </n-space>
      <div class="hint">
        说明：每群可绑定一个或多个负责人，也可直接绑定部门（部门全员生效）；该群的客户提问考核全部绑定负责人的回复时效。<br />
        批量绑定：先「导出 Excel」，可修改 B 列「群名」与 E 列「负责人企微ID」（E 列留空=清除该群绑定）后「导入批量绑定」。A 列群ID 勿改。
      </div>
      <input ref="fileInput" type="file" accept=".xlsx" style="display: none" @change="onImportFile" />
    </n-card>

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

    <room-bindings-drawer
      v-model:show="drawerShow"
      :roomid="drawerRoom?.roomid ?? null"
      :room-name="drawerRoom?.room_name ?? null"
      :staff-list="staffList"
      :department-options="departmentOptions"
      @saved="onDrawerSaved"
    />
  </div>
</template>

<style scoped>
.room-view { padding: 16px; }
.search-card { margin-bottom: 16px; }
.table-card { padding: 0; }
.hint { margin-top: 10px; font-size: 12px; color: #9ca3af; }
.binding-cell { display: flex; align-items: center; gap: 6px; min-height: 24px; }
.binding-cell-placeholder { font-size: 12px; color: #9ca3af; }
</style>
