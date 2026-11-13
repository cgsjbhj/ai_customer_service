<script setup lang="ts">
import { h, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  NButton,
  NCard,
  NDataTable,
  NDatePicker,
  NEmpty,
  NImage,
  NImageGroup,
  NModal,
  NSkeleton,
  NSpace,
  NText,
  useMessage,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import {
  listAvailableDates,
  listGroups,
  listMessages,
  exportChatRecords,
} from '@/api/modules/chat-record'
import type { ChatMessageItem, ChatRecordGroupItem } from '@/api/modules/chat-record'
import GPagination from '@/components/common/Pagination.vue'
import PageLayout from '@/components/common/PageLayout.vue'

const message = useMessage()
const route = useRoute()

// ── 状态 ──────────────────────────────────────────────

const availableDates = ref<string[]>([])
const selectedDate = ref<number | null>(null)
const groups = ref<ChatRecordGroupItem[]>([])
const groupsLoading = ref(false)
const groupsFirstLoaded = ref(false)
const exporting = ref(false)

// ── 模态框状态 ─────────────────────────────────────────
const showModal = ref(false)
const modalMessages = ref<ChatMessageItem[]>([])
const modalRoomName = ref('')
const modalLoading = ref(false)

// ── 分页状态（群聊列表） ──────────────────────────────
const groupsCurrentPage = ref(1)
const groupsPageSize = ref(20)
const groupsTotal = ref(0)

// ── 工具函数 ─────────────────────────────────────────

function getDateString(ts: number): string {
  const d = new Date(ts)
  const pad = (n: number) => n.toString().padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function isDateDisabled(ts: number): boolean {
  const date = new Date(ts)
  // 归一化到当天 00:00:00 用于比较
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())

  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())

  const thirtyOneDaysAgo = new Date(today)
  thirtyOneDaysAgo.setDate(today.getDate() - 31)

  return d < thirtyOneDaysAgo || d > today
}

// ── 数据加载 ──────────────────────────────────────────

async function loadDates() {
  try {
    availableDates.value = (await listAvailableDates()) ?? []
  } catch (e: any) {
    message.error('加载日期列表失败: ' + (e.message ?? e))
  }
}

async function loadGroups() {
  groupsLoading.value = true
  try {
    const dateStr = selectedDate.value ? getDateString(selectedDate.value) : undefined
    const resp = await listGroups(dateStr, groupsCurrentPage.value, groupsPageSize.value)
    groups.value = resp.items ?? []
    groupsTotal.value = resp.total ?? 0
  } catch (e: any) {
    message.error('加载群聊列表失败: ' + (e.message ?? e))
  } finally {
    groupsLoading.value = false
    groupsFirstLoaded.value = true
  }
}

async function openMessageModal(roomid: string, room_name: string | null | undefined, anchorMs?: number) {
  if (!selectedDate.value) return
  const dateStr = getDateString(selectedDate.value)
  modalLoading.value = true
  showModal.value = true
  modalRoomName.value = room_name || roomid
  try {
    const resp = await listMessages(dateStr, roomid, 1, 0)
    modalMessages.value = resp.messages ?? []
    // 锚点定位（spec: timeout-message-context）：消息从首条超时消息附近开始展示
    if (anchorMs) modalMessages.value = sliceFromAnchor(modalMessages.value, anchorMs)
  } catch (e: any) {
    message.error('加载消息失败: ' + (e.message ?? e))
    modalMessages.value = []
  } finally {
    modalLoading.value = false
  }
}

// msgtime 为 "YYYY-MM-DD HH:MM:SS"（北京时间）；解析失败返回 null（定位降级为不切片）
function parseMsgMs(msgtime: string): number | null {
  const ts = Date.parse(`${msgtime.replace(' ', 'T')}+08:00`)
  return Number.isNaN(ts) ? null : ts
}

function sliceFromAnchor(list: ChatMessageItem[], anchorMs: number): ChatMessageItem[] {
  const idx = list.findIndex((m) => {
    const ms = parseMsgMs(m.msgtime)
    return ms !== null && ms >= anchorMs - 2000
  })
  return idx > 0 ? list.slice(idx) : list
}

function closeModal() {
  showModal.value = false
  modalMessages.value = []
}

function onDateChange(ts: number | null) {
  selectedDate.value = ts
  groupsCurrentPage.value = 1
  loadGroups()
}

function onGroupsPageChange(page: number) {
  groupsCurrentPage.value = page
  loadGroups()
}

function onGroupsPageSizeChange(pageSize: number) {
  groupsPageSize.value = pageSize
  groupsCurrentPage.value = 1
  loadGroups()
}

// ── 导出 ─────────────────────────────────────────────

async function handleExport() {
  if (!selectedDate.value || exporting.value) return
  exporting.value = true
  try {
    const res = await exportChatRecords(getDateString(selectedDate.value))
    // base64 → 二进制字节 → Blob 下载（复用超时会话导出范式）
    const bin = atob(res.content_base64)
    const bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    const blob = new Blob([bytes], {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = res.filename
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    message.success('已开始下载')
  } catch (e: unknown) {
    message.error('导出失败: ' + (e instanceof Error ? e.message : String(e)))
  } finally {
    exporting.value = false
  }
}

// ── 获取昨天日期（默认选择） ──────────────────────────
function getYesterdayTs(): number {
  const now = new Date()
  now.setDate(now.getDate() - 1)
  now.setHours(0, 0, 0, 0)
  return now.getTime()
}

// ── NDataTable 表格配置 ────────────────────────────────

const groupColumns: DataTableColumns<ChatRecordGroupItem> = [
  {
    title: '群名称',
    key: 'room_name',
    render(row: ChatRecordGroupItem) {
      return h('span', row.room_name || row.roomid)
    },
  },
  {
    title: '采集日期',
    key: 'collect_date',
    width: 120,
  },
  {
    title: '消息数',
    key: 'message_count',
    width: 90,
  },
  {
    title: '操作',
    key: 'actions',
    width: 80,
    render(row: ChatRecordGroupItem) {
      return h(
        NButton,
        {
          size: 'small',
          type: 'primary',
          ghost: true,
          onClick: () => openMessageModal(row.roomid, row.room_name),
        },
        { default: () => '查看' },
      )
    },
  },
]

const messageColumns: DataTableColumns<ChatMessageItem> = [
  {
    title: '发送人',
    key: 'from_user_name',
    width: 120,
  },
  {
    title: '发送人类型',
    key: 'sender_type',
    width: 120,
    render(row: ChatMessageItem) {
      let typeText = ''
      switch (row.sender_type) {
        case 1:
          typeText = '机器人'
          break
        case 2:
          typeText = '员工'
          break
        case 3:
          typeText = '客户'
          break
        default:
          typeText = '未知'
      }
      return h('span', typeText)
    },
  },
  {
    title: '发送内容',
    key: 'content',
    render(row: ChatMessageItem) {
      // image 消息且 image_url 非空 → 渲染 NImage 缩略图（点击全屏预览）
      if (row.msgtype === 'image' && row.image_url) {
        return h(NImage, {
          src: row.image_url,
          objectFit: 'cover',
          width: 80,
          height: 80,
          previewDisabled: false,
          alt: '聊天图片',
        })
      }
      // 其余情况保留原占位逻辑：有 content 显示 content；
      // 无 content 的 image 消息回退「【图片】」文字，不渲染 NImage、不抛错
      return h(
        'span',
        { style: 'white-space: pre-wrap; word-break: break-word;' },
        row.content || (row.msgtype === 'image' ? '【图片】' : ''),
      )
    },
  },
  {
    title: '消息时间',
    key: 'msgtime',
    width: 180,
    render(row: ChatMessageItem) {
      return h('span', row.msgtime)
    },
  },
]

// ── 初始化 ────────────────────────────────────────────

async function applySummaryDeepLink(): Promise<boolean> {
  const collectDate =
    typeof route.query.collect_date === 'string' ? route.query.collect_date : undefined
  const roomid = typeof route.query.roomid === 'string' ? route.query.roomid : undefined
  if (!collectDate || !roomid || !/^\d{4}-\d{2}-\d{2}$/.test(collectDate)) return false
  const timestamp = new Date(`${collectDate}T00:00:00`).getTime()
  if (Number.isNaN(timestamp)) return false
  // 时间锚点（spec: timeout-message-context）：超时事件首条消息毫秒时间戳, 弹窗从该消息附近开始
  const anchorRaw = typeof route.query.t === 'string' ? Number(route.query.t) : NaN
  const anchorMs = Number.isFinite(anchorRaw) && anchorRaw > 0 ? anchorRaw : undefined
  selectedDate.value = timestamp
  await loadGroups()
  await openMessageModal(roomid, groups.value.find((item) => item.roomid === roomid)?.room_name, anchorMs)
  return true
}

watch(
  () => [route.query.collect_date, route.query.roomid, route.query.t],
  () => {
    void applySummaryDeepLink()
  },
)

onMounted(async () => {
  if (await applySummaryDeepLink()) {
    await loadDates()
    return
  }
  selectedDate.value = getYesterdayTs()
  await loadDates()
  await loadGroups()
})
</script>

<template>
  <PageLayout>
    <template #header>
      <NCard title="群聊记录" :bordered="false">
        <NSpace align="center">
          <NText depth="3">日期筛选：</NText>
          <NDatePicker
            v-model:value="selectedDate"
            type="date"
            :default-value="Date.now() - 86400000"
            :is-date-disabled="isDateDisabled"
            :clearable="true"
            placeholder="选择有数据的日期"
            @update:value="onDateChange"
            style="width: 240px"
          />
          <NButton
            type="primary"
            ghost
            :loading="exporting"
            :disabled="!selectedDate || exporting"
            @click="handleExport"
          >
            导出
          </NButton>
        </NSpace>
      </NCard>
    </template>

    <NCard
      title="群聊列表"
      :loading="groupsLoading"
      size="small"
      class="table-card"
      content-style="flex: 1; min-height: 0; display: flex; flex-direction: column;"
    >
      <template #header-extra>
        <NText depth="3">共 {{ groupsTotal }} 条记录</NText>
      </template>

      <!-- 首载微光骨架；数据/空态切换走过渡，翻页/换日保留卡片 loading -->
      <transition name="motion-fade" mode="out-in">
        <div v-if="!groupsFirstLoaded" key="skeleton" class="skeleton-shimmer table-skeleton">
          <n-skeleton :width="'100%'" :height="34" :sharp="false" />
          <n-skeleton v-for="i in 6" :key="i" :width="'100%'" :height="42" :sharp="false" />
        </div>
        <NDataTable
          v-else-if="groups.length > 0"
          key="table"
          :columns="groupColumns"
          :data="groups"
          :bordered="false"
          :single-line="false"
          :flex-height="true"
          style="flex: 1; min-height: 0"
          size="small"
        />
        <NEmpty v-else key="empty" description="暂无群聊记录" />
      </transition>
    </NCard>

    <template #footer>
      <GPagination
        v-if="groupsTotal > 0"
        v-model:page="groupsCurrentPage"
        v-model:pageSize="groupsPageSize"
        :total="groupsTotal"
        @update:page="onGroupsPageChange"
        @update:page-size="onGroupsPageSizeChange"
      />
    </template>
  </PageLayout>

  <!-- 消息弹窗 -->
  <NModal
    v-model:show="showModal"
    title="消息记录"
    :loading="modalLoading"
    preset="card"
    style="width: 800px"
    :bordered="false"
    :segmented="false"
    @close="closeModal"
  >
    <template #header>
      <NText strong>{{ modalRoomName }}</NText>
    </template>

    <!-- NImageGroup 包裹表格：使 render 函数内 NImage 的预览被同群接管，可连续翻阅 -->
    <NImageGroup>
      <NDataTable
        v-if="modalMessages.length > 0"
        :columns="messageColumns"
        :data="modalMessages"
        :bordered="true"
        :single-line="false"
        size="small"
        :max-height="600"
        striped
      />
      <NEmpty v-else description="暂无消息" />
    </NImageGroup>
  </NModal>
</template>

<style scoped>
.table-card {
  flex: 1;
  min-height: 0;
}
</style>
