<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NCard,
  NCheckbox,
  NDataTable,
  NDrawer,
  NDrawerContent,
  NInput,
  NSelect,
  NSpace,
  NTag,
  useMessage,
} from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { addFilterWord, listFilterWords, listTimeoutEvents, removeFilterWord } from '@/api/modules/reply-timeout'
import type { FilterWordsData, TimeoutEventItem, WhitelistEntry } from '@/api/modules/reply-timeout'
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
const router = useRouter()

// 首条消息毫秒时间戳 → 北京时间日期串（固定 +8 换算, 不依赖浏览器时区）
function cstDateString(ms: number): string {
  return new Date(ms + 8 * 3600 * 1000).toISOString().slice(0, 10)
}

// 后端 UTC ISO 时间串 → 北京时间「YYYY-MM-DD HH:mm:ss」（固定 +8, 不依赖浏览器时区）
// 后端 reminded_at/replied_at 均为 +00:00 偏移的 ISO 串, 直接字符串截断会把 UTC 当本地时间展示
function cstDateTimeString(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.replace('T', ' ').slice(0, 19)
  return new Date(d.getTime() + 8 * 3600 * 1000).toISOString().slice(0, 19).replace('T', ' ')
}

// 首条客户消息毫秒时间戳 → 北京时间「YYYY-MM-DD HH:mm:ss」（固定 +8, 与本页时间口径一致）
// 展示口径：超时判定起点 = 触发回合的首条客户消息（first_at）, 而非提醒/会话时间
function cstMsDateTimeString(ms: number | null | undefined): string {
  if (!ms) return ''
  return new Date(ms + 8 * 3600 * 1000).toISOString().slice(0, 19).replace('T', ' ')
}

// 查看消息（spec: timeout-message-context）：跳转聊天记录页深链, 按群+首条消息日期+时间锚点定位
function viewMessages(row: TimeoutEventItem): void {
  void router.push({
    name: 'chat-records',
    query: {
      collect_date: cstDateString(row.first_at),
      roomid: row.roomid,
      t: String(row.first_at),
    },
  })
}

// ── 过滤词池（spec: timeout-filter-pool）：勾选即入池, 无二级确认 ──

const message = useMessage()
const pooledWords = ref<Set<string>>(new Set())
const showLibrary = ref(false)
const library = ref<FilterWordsData>({ preset: [], custom: [] })
const libraryLoading = ref(false)

function isPooled(row: TimeoutEventItem): boolean {
  return pooledWords.value.has((row.excerpt ?? '').trim())
}

// 非文本占位摘要（【图片】/[image] 等）不可入池
function poolDisabled(row: TimeoutEventItem): boolean {
  const excerpt = (row.excerpt ?? '').trim()
  return !excerpt || /^【.*】$/.test(excerpt) || /^\[.*\]$/.test(excerpt)
}

async function togglePool(row: TimeoutEventItem, checked: boolean): Promise<void> {
  if (poolDisabled(row)) return
  const word = (row.excerpt ?? '').trim()
  if (!word) return
  if (!checked) {
    // 取消勾选 = 移出过滤池（预置词库只读, 后端拒绝并提示）
    try {
      const res = await removeFilterWord(word)
      if (res.removed) {
        pooledWords.value.delete(word)
        message.success(`已移出过滤池：${word}`)
      } else {
        message.warning('词条不在过滤池中')
      }
    } catch (e: any) {
      message.error('移出失败: ' + (e?.message ?? e))
    }
    return
  }
  try {
    const res = await addFilterWord(row.excerpt ?? '')
    pooledWords.value.add(res.word)
    if (res.added) message.success(`已加入过滤池：${res.word}`)
    else message.warning(`词条已存在：${res.word}`)
  } catch (e: any) {
    message.error('入池失败: ' + (e?.message ?? e))
  }
}

async function openLibrary(): Promise<void> {
  showLibrary.value = true
  libraryLoading.value = true
  try {
    library.value = await listFilterWords()
  } catch (e: any) {
    message.error('加载词库失败: ' + (e?.message ?? e))
  } finally {
    libraryLoading.value = false
  }
}

async function onRemoveCustom(entry: WhitelistEntry): Promise<void> {
  try {
    const res = await removeFilterWord(entry.word)
    if (res.removed) {
      library.value.custom = library.value.custom.filter((c) => c.word !== entry.word)
      pooledWords.value.delete(entry.word)
      message.success(`已删除词条：${entry.word}`)
    }
  } catch (e: any) {
    message.error('删除失败: ' + (e?.message ?? e))
  }
}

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
  {
    title: '入池',
    key: 'pool',
    width: 60,
    render: (r) =>
      h(NCheckbox, {
        checked: isPooled(r),
        disabled: poolDisabled(r),
        size: 'small',
        'onUpdate:checked': (v: boolean) => void togglePool(r, v),
      }),
  },
  { title: '群名', key: 'room_name', width: 220, ellipsis: { tooltip: true }, render: (r) => r.room_name || r.roomid },
  { title: '问题摘要', key: 'excerpt', width: 200, ellipsis: { tooltip: true }, render: (r) => r.excerpt ?? '-' },
  {
    title: '负责人',
    key: 'staff_name',
    width: 110,
    render: (r) => h(NTag, { type: 'info', size: 'small', round: true }, { default: () => r.staff_name || r.staff_wx_id }),
  },
  { title: '规则', key: 'rule_name', width: 130, render: (r) => `${r.rule_name}（${Math.ceil(r.threshold_seconds / 60)}分钟）` },
  {
    // 提问时间 = 触发超时判定的首条客户消息时间（first_at）, 与提醒时间区分避免误读为会话开始
    title: '提问时间',
    key: 'first_at',
    width: 160,
    render: (r) => cstMsDateTimeString(r.first_at) || '-',
  },
  { title: '提醒时间', key: 'reminded_at', width: 160, render: (r) => cstDateTimeString(r.reminded_at) },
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
    render: (r) => cstDateTimeString(r.replied_at) || '-',
  },
  {
    title: '操作',
    key: 'actions',
    width: 90,
    render: (r) =>
      h(
        NButton,
        { size: 'small', type: 'primary', ghost: true, onClick: () => viewMessages(r) },
        { default: () => '查看消息' },
      ),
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
  void loadPool()
})

async function loadPool(): Promise<void> {
  try {
    const words = await listFilterWords()
    pooledWords.value = new Set([...words.preset, ...words.custom.map((c) => c.word)])
  } catch {
    pooledWords.value = new Set() // 词库加载失败不阻断列表, 勾选时后端幂等兜底
  }
}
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
          <n-button quaternary @click="openLibrary">过滤词库</n-button>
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

    <!-- 过滤词库（spec: timeout-filter-pool）：预置只读 + 自定义可删 -->
    <n-drawer v-model:show="showLibrary" :width="420">
      <n-drawer-content title="过滤词库" closable>
        <n-space vertical :size="12">
          <div>
            <n-tag v-for="w in library.preset" :key="w" size="small" round style="margin: 0 8px 8px 0">{{ w }}</n-tag>
          </div>
          <div v-if="libraryLoading">加载中…</div>
          <div v-else-if="library.custom.length === 0" style="color: #999">暂无自定义词条（在列表勾选事件即可入池）</div>
          <n-space v-else v-for="entry in library.custom" :key="entry.word" align="center" :size="8">
            <n-tag size="small" :bordered="false">{{ entry.word }}</n-tag>
            <n-tag size="small" type="info" :bordered="false">{{ entry.mode === 'exact' ? '完全匹配' : '包含' }}</n-tag>
            <n-tag v-if="entry.source === 'timeout_record'" size="small" type="warning" :bordered="false">勾选沉淀</n-tag>
            <n-button size="tiny" quaternary type="error" @click="onRemoveCustom(entry)">删除</n-button>
          </n-space>
        </n-space>
      </n-drawer-content>
    </n-drawer>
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
