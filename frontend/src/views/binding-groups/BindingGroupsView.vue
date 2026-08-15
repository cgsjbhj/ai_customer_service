<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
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
  NSpace,
  NSwitch,
  NTag,
} from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import { listStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'
import { listRooms } from '@/api/modules/room'
import type { RoomPublic } from '@/api/modules/room'
import {
  deleteBindingGroup,
  getBindingGroup,
  listBindingGroups,
  saveBindingGroup,
} from '@/api/modules/binding-group'
import type { BindingGroupPublic, BindingGroupSaveRequest } from '@/api/modules/binding-group'

const TIME_SLOT_LABELS: Record<string, string> = { all: '全天', day: '白天', evening: '晚间', night: '凌晨' }
const MODE_LABELS: Record<string, string> = { auto: '自动派生', exclusive: '独占', shared: '共享' }
const TIME_SLOT_OPTIONS: SelectOption[] = [
  { label: '全天 (all)', value: 'all' },
  { label: '白天 (day)', value: 'day' },
  { label: '晚间 (evening)', value: 'evening' },
  { label: '凌晨 (night)', value: 'night' },
]
const MODE_OPTIONS: SelectOption[] = [
  { label: '自动派生（按组内人数：1=独占，≥2=共享）', value: 'auto' },
  { label: '独占 (exclusive)', value: 'exclusive' },
  { label: '共享 (shared)', value: 'shared' },
]
const timeSlotLabel = (v: string): string => TIME_SLOT_LABELS[v] ?? v
const modeLabel = (v: string): string => MODE_LABELS[v] ?? v

// ── 列表 ──────────────────────────────────────────────
const items = ref<BindingGroupPublic[]>([])
const loading = ref(false)
const keyword = ref('')
const pagination = reactive({
  page: 1, pageSize: 20, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

// ── 选项 ──────────────────────────────────────────────
const staffList = ref<StaffPublic[]>([])
const roomList = ref<RoomPublic[]>([])
const staffOptions = computed<SelectOption[]>(
  () => staffList.value.map((s) => ({ label: `${s.name} (${s.wx_user_id})`, value: s.id })) as SelectOption[]
)
const roomOptions = computed<SelectOption[]>(
  () => roomList.value.map((r) => ({ label: r.room_name || r.roomid, value: r.roomid })) as SelectOption[]
)

// ── 新建/编辑弹窗 ─────────────────────────────────────
const showEdit = ref(false)
const saving = ref(false)
const editForm = reactive<BindingGroupSaveRequest>({
  id: null, name: '', time_slot: 'all', mode: 'auto', is_active: true, staff_ids: [], roomids: [],
})

function resetForm(): void {
  Object.assign(editForm, {
    id: null, name: '', time_slot: 'all', mode: 'auto', is_active: true, staff_ids: [], roomids: [],
  })
}

function openCreate(): void {
  resetForm()
  showEdit.value = true
}

async function openEdit(row: BindingGroupPublic): Promise<void> {
  try {
    const detail = await getBindingGroup(row.id)
    Object.assign(editForm, {
      id: detail.id,
      name: detail.name,
      time_slot: detail.time_slot,
      mode: detail.mode,
      is_active: detail.is_active,
      staff_ids: detail.members.map((m) => m.staff_id),
      roomids: detail.rooms.map((r) => r.roomid),
    })
    showEdit.value = true
  } catch {
    /* 错误已由拦截器弹窗 */
  }
}

async function submit(): Promise<void> {
  if (!editForm.name.trim()) {
    message.warning('请输入绑定组名称')
    return
  }
  if (editForm.staff_ids.length === 0 || editForm.roomids.length === 0) {
    message.warning('请至少选择 1 名成员和 1 个群')
    return
  }
  saving.value = true
  try {
    await saveBindingGroup({ ...editForm })
    message.success(editForm.id ? '已更新绑定组' : '已创建绑定组')
    showEdit.value = false
    await load(false)
  } finally {
    saving.value = false
  }
}

async function onToggleActive(row: BindingGroupPublic): Promise<void> {
  try {
    const detail = await getBindingGroup(row.id)
    await saveBindingGroup({
      id: detail.id,
      name: detail.name,
      time_slot: detail.time_slot,
      mode: detail.mode,
      is_active: !detail.is_active,
      staff_ids: detail.members.map((m) => m.staff_id),
      roomids: detail.rooms.map((r) => r.roomid),
    })
    message.success(detail.is_active ? '已停用' : '已启用')
    await load(false)
  } catch {
    /* 错误已由拦截器弹窗 */
  }
}

async function onDelete(row: BindingGroupPublic): Promise<void> {
  await deleteBindingGroup(row.id)
  message.success('已删除')
  await load(false)
}

// ── 表格 ──────────────────────────────────────────────
const columns = computed<DataTableColumns<BindingGroupPublic>>(() => [
  { title: 'ID', key: 'id', width: 70 },
  { title: '名称', key: 'name', width: 180, ellipsis: { tooltip: true } },
  { title: '时段', key: 'time_slot', width: 100, render: (r) => timeSlotLabel(r.time_slot) },
  { title: '模式', key: 'mode', width: 100, render: (r) => modeLabel(r.mode) },
  { title: '成员数', key: 'member_count', width: 80 },
  { title: '群数', key: 'room_count', width: 70 },
  {
    title: '状态', key: 'is_active', width: 90,
    render: (r) => h(NTag, { type: r.is_active ? 'success' : 'default', size: 'small', round: true }, { default: () => (r.is_active ? '启用' : '停用') }),
  },
  {
    title: '操作', key: 'actions', width: 220,
    render: (r) => h(NSpace, { size: 4 }, {
      default: () => [
        h(NButton, { size: 'small', quaternary: true, type: 'primary', onClick: () => openEdit(r) }, { default: () => '编辑' }),
        h(NButton, { size: 'small', quaternary: true, onClick: () => onToggleActive(r) }, { default: () => (r.is_active ? '停用' : '启用') }),
        h(
          NPopconfirm,
          { onPositiveClick: () => onDelete(r) },
          {
            trigger: () => h(NButton, { size: 'small', quaternary: true, type: 'error' }, { default: () => '删除' }),
            default: () => '确认删除该绑定组？',
          }
        ),
      ],
    }),
  },
])

// ── 加载 ──────────────────────────────────────────────
async function load(reset = false): Promise<void> {
  if (reset) pagination.page = 1
  loading.value = true
  try {
    const res = await listBindingGroups({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: keyword.value || undefined,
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

async function fetchAllRooms(): Promise<RoomPublic[]> {
  // 分页循环拉取全量群（编辑弹窗群选项需要完整列表，单页会截断）
  const all: RoomPublic[] = []
  let page = 1
  for (;;) {
    const res = await listRooms({ page, page_size: 1000 })
    all.push(...res.items)
    if (all.length >= res.total || res.items.length === 0) break
    page += 1
  }
  return all
}

async function fetchAllStaff(): Promise<StaffPublic[]> {
  // 分页循环拉取全量在职员工
  const all: StaffPublic[] = []
  let page = 1
  for (;;) {
    const res = await listStaff({ page, page_size: 1000, is_active: true })
    all.push(...res.items)
    if (all.length >= res.total || res.items.length === 0) break
    page += 1
  }
  return all
}

async function loadOptions(): Promise<void> {
  const [staffRes, roomRes] = await Promise.all([
    fetchAllStaff().catch(() => [] as StaffPublic[]),
    fetchAllRooms().catch(() => [] as RoomPublic[]),
  ])
  staffList.value = staffRes
  roomList.value = roomRes
}

onMounted(() => {
  void loadOptions()
  void load(true)
})
</script>

<template>
  <div class="bg-view">
    <n-card title="绑定组管理" :bordered="false" class="search-card">
      <n-space align="center" justify="space-between" wrap>
        <n-space align="center" :size="12">
          <n-input v-model:value="keyword" placeholder="搜索绑定组名称" clearable style="width: 240px" @keyup.enter="onSearch" />
          <n-button type="primary" @click="onSearch">搜索</n-button>
        </n-space>
        <n-button type="primary" @click="openCreate">+ 新建绑定组</n-button>
      </n-space>
      <div class="hint">
        绑定组用于「多人多群」共享值班：组内所有员工共同负责组内所有群（在所选时段）。单人单群可直接在「群绑定管理」设负责人，或在此建仅含 1 人 1 群的组。负责模式默认按组内人数自动派生（1 人=独占，≥2 人=共享），可手动覆盖。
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

    <!-- 新建/编辑弹窗 -->
    <n-modal v-model:show="showEdit" :mask-closable="false">
      <n-card :title="editForm.id ? '编辑绑定组' : '新建绑定组'" :bordered="false" style="width: 580px" role="dialog">
        <n-form :model="editForm" label-placement="top">
          <n-form-item label="名称" required>
            <n-input v-model:value="editForm.name" placeholder="如：央厨值班组" />
          </n-form-item>
          <n-space :size="16">
            <n-form-item label="值班时段" style="width: 220px">
              <n-select v-model:value="editForm.time_slot" :options="TIME_SLOT_OPTIONS" />
            </n-form-item>
            <n-form-item label="负责模式" style="width: 280px">
              <n-select v-model:value="editForm.mode" :options="MODE_OPTIONS" />
            </n-form-item>
          </n-space>
          <n-form-item label="启用">
            <n-switch v-model:value="editForm.is_active" />
          </n-form-item>
          <n-form-item label="成员（值班员工）">
            <n-select
              v-model:value="editForm.staff_ids"
              multiple
              filterable
              :options="staffOptions"
              placeholder="选择值班员工（可多选）"
              :max-tag-count="10"
            />
          </n-form-item>
          <n-form-item label="负责群">
            <n-select
              v-model:value="editForm.roomids"
              multiple
              filterable
              :clear-filter-after-select="false"
              :options="roomOptions"
              placeholder="选择负责的群（可多选，选中后保留搜索条件）"
              :max-tag-count="10"
            />
          </n-form-item>
        </n-form>
        <template #footer>
          <n-space justify="end">
            <n-button @click="showEdit = false">取消</n-button>
            <n-button type="primary" :loading="saving" @click="submit">保存</n-button>
          </n-space>
        </template>
      </n-card>
    </n-modal>
  </div>
</template>

<style scoped>
.bg-view { padding: 16px; }
.search-card { margin-bottom: 16px; }
.table-card { padding: 0; }
.hint { margin-top: 10px; font-size: 12px; color: #9ca3af; line-height: 1.7; }
</style>
