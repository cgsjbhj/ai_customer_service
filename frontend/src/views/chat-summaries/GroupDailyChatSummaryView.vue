<script setup lang="ts">
import { h, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NCard,
  NDataTable,
  NDatePicker,
  NDrawer,
  NDrawerContent,
  NEmpty,
  NSpace,
  NTag,
  NText,
  useMessage,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import GPagination from '@/components/common/Pagination.vue'
import PageLayout from '@/components/common/PageLayout.vue'
import {
  getSummaryDetail,
  listSummaries,
  listSummaryDates,
} from '@/api/modules/group-daily-chat-summary'
import type {
  GroupDailySummaryDetail,
  GroupDailySummaryListItem,
} from '@/api/modules/group-daily-chat-summary'

const router = useRouter()
const message = useMessage()
const dates = ref<string[]>([])
const selectedDate = ref<number | null>(null)
const items = ref<GroupDailySummaryListItem[]>([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const detail = ref<GroupDailySummaryDetail | null>(null)
const detailLoading = ref(false)
const showDetail = ref(false)

function dateString(value: number): string {
  const date = new Date(value)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function disabledDate(value: number): boolean {
  return !dates.value.includes(dateString(value))
}

async function loadList(): Promise<void> {
  loading.value = true
  try {
    const response = await listSummaries({
      collect_date: selectedDate.value ? dateString(selectedDate.value) : undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    items.value = response.items
    total.value = response.total
  } catch (error: any) {
    message.error(`加载群聊摘要失败: ${error.message ?? error}`)
  } finally {
    loading.value = false
  }
}

function onDateChange(): void {
  page.value = 1
  loadList()
}

function onPageSizeChange(): void {
  page.value = 1
  loadList()
}

async function openDetail(row: GroupDailySummaryListItem): Promise<void> {
  showDetail.value = true
  detailLoading.value = true
  try {
    detail.value = await getSummaryDetail({ collect_date: row.collect_date, roomid: row.roomid })
  } catch (error: any) {
    detail.value = null
    message.error(`加载摘要详情失败: ${error.message ?? error}`)
  } finally {
    detailLoading.value = false
  }
}

function openRawRecord(): void {
  if (!detail.value) return
  const { href } = router.resolve({
    name: 'chat-records',
    query: { collect_date: detail.value.collect_date, roomid: detail.value.roomid },
  })
  window.open(href, '_blank')
}

const columns: DataTableColumns<GroupDailySummaryListItem> = [
  { title: '群名称', key: 'room_name', render: (row) => h('span', row.room_name || row.roomid) },
  { title: '日期', key: 'collect_date', width: 120 },
  { title: '消息数', key: 'source_message_count', width: 90 },
  { title: '概览', key: 'overview', ellipsis: { tooltip: true } },
  {
    title: '最高风险',
    key: 'highest_risk_level',
    width: 110,
    render: (row) =>
      row.highest_risk_level
        ? h(
            NTag,
            {
              type:
                row.highest_risk_level === 'high'
                  ? 'error'
                  : row.highest_risk_level === 'medium'
                    ? 'warning'
                    : 'success',
              size: 'small',
            },
            { default: () => row.highest_risk_level },
          )
        : '-',
  },
  { title: '生成时间', key: 'generated_at', width: 170 },
  {
    title: '操作',
    key: 'actions',
    width: 100,
    render: (row) =>
      h(
        NButton,
        { size: 'small', type: 'primary', ghost: true, onClick: () => openDetail(row) },
        { default: () => '查看摘要' },
      ),
  },
]

onMounted(async () => {
  try {
    dates.value = await listSummaryDates()
    if (dates.value[0]) selectedDate.value = new Date(`${dates.value[0]}T00:00:00`).getTime()
    await loadList()
  } catch (error: any) {
    message.error(`加载摘要日期失败: ${error.message ?? error}`)
  }
})
</script>

<template>
  <PageLayout>
    <template #header>
      <NCard title="群聊摘要" :bordered="false">
        <NSpace align="center">
          <NText depth="3">日期筛选：</NText>
          <NDatePicker
            v-model:value="selectedDate"
            type="date"
            :is-date-disabled="disabledDate"
            :clearable="false"
            @update:value="onDateChange"
          />
        </NSpace>
      </NCard>
    </template>

    <NCard
      title="摘要列表"
      :loading="loading"
      size="small"
      class="table-card"
      content-style="flex: 1; min-height: 0; display: flex; flex-direction: column;"
    >
      <NDataTable
        v-if="items.length"
        :columns="columns"
        :data="items"
        :bordered="false"
        :single-line="false"
        :flex-height="true"
        style="flex: 1; min-height: 0"
        size="small"
      />
      <NEmpty v-else description="暂无群聊摘要" />
    </NCard>

    <template #footer>
      <GPagination
        v-if="total"
        v-model:page="page"
        v-model:pageSize="pageSize"
        :total="total"
        @update:page="loadList"
        @update:page-size="onPageSizeChange"
      />
    </template>
  </PageLayout>
  <NDrawer v-model:show="showDetail" :width="720">
    <NDrawerContent :title="detail?.room_name || '群聊摘要'" :loading="detailLoading" closable>
      <template v-if="detail">
        <NText strong>会话概览</NText>
        <p>{{ detail.summary.overview || '暂无概览' }}</p>
        <NText strong>客户诉求/问题</NText>
        <p v-for="item in detail.summary.customer_issues" :key="item.title">
          {{ item.title }}：{{ item.detail }}
        </p>
        <NText strong>客服处理</NText>
        <p v-for="item in detail.summary.service_actions" :key="item.action">
          {{ item.action }}：{{ item.outcome }}
        </p>
        <NText strong>待跟进事项</NText>
        <p v-for="item in detail.summary.follow_ups" :key="item.item">{{ item.item }}</p>
        <NText strong>风险</NText>
        <p v-for="item in detail.summary.risks" :key="item.description">
          {{ item.description }}（{{ item.level }}）
        </p>
        <NText strong>原文证据</NText>
        <p v-for="item in detail.evidence" :key="item.msgid">
          {{ item.msgtime }} {{ item.from_user_name || item.from_user }}：{{ item.content }}
        </p>
        <NButton type="primary" @click="openRawRecord">查看原记录</NButton>
      </template>
    </NDrawerContent>
  </NDrawer>
</template>

<style scoped>
.table-card {
  flex: 1;
  min-height: 0;
}
</style>
