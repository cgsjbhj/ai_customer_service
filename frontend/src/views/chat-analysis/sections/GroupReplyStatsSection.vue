<script setup lang="ts">
import { computed, ref } from 'vue'
import { NDataTable, NEmpty, NInput, NSelect, NSpin } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import type { GroupReplyStatsItem, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: GroupReplyStatsItem[] | null
  loading: boolean
  /** 月报模式：回复量为群·日口径，带口径注记 */
  isMonthly: boolean
  exportLocate: ReportExportParams
}>()

// ── 客户端筛选：部门 chip + 员工/企微id 搜索（与导出过滤同口径） ──
const departmentFilter = ref('')
const searchText = ref('')

// 按部门分组展示：部门id升序、无部门归末尾「未分配部门」、组内保持回复量(群)降序；
// 全部无部门信息（历史数据）时分组数为 0，模板回退单张总表（筛选手工应用）
interface GroupReplyDepartmentGroup {
  departmentId: number
  departmentName: string
  items: GroupReplyStatsItem[]
}
const allGroups = computed<GroupReplyDepartmentGroup[]>(() => {
  const items = props.data ?? []
  if (!items.some((i) => i.department_id != null)) return []
  const grouped = new Map<number, GroupReplyDepartmentGroup>()
  const unassigned: GroupReplyStatsItem[] = []
  for (const i of items) {
    if (i.department_id == null) { unassigned.push(i); continue }
    const entry = grouped.get(i.department_id)
    if (entry) entry.items.push(i)
    else grouped.set(i.department_id, { departmentId: i.department_id, departmentName: i.department_name || '未命名部门', items: [i] })
  }
  const groups = [...grouped.values()].sort((a, b) => a.departmentId - b.departmentId)
  if (unassigned.length) groups.push({ departmentId: -1, departmentName: '未分配部门', items: unassigned })
  return groups
})
const departmentOptions = computed(() => [
  { label: '全部部门', value: '' },
  ...allGroups.value.map((g) => ({ label: g.departmentName, value: g.departmentName })),
])
function matchItem(i: GroupReplyStatsItem): boolean {
  const q = searchText.value.trim().toLowerCase()
  if (!q) return true
  return (
    (i.staff_name ?? '').toLowerCase().includes(q) ||
    i.responder_wx_user_id.toLowerCase().includes(q)
  )
}
const filteredGroups = computed(() =>
  allGroups.value
    .filter((g) => !departmentFilter.value || g.departmentName === departmentFilter.value)
    .map((g) => ({ ...g, items: g.items.filter(matchItem) }))
    .filter((g) => g.items.length),
)
const flatFiltered = computed(() => (props.data ?? []).filter(matchItem))

// 回复量列标题随报告模式区分：月报为群·日口径（每自然日每群记 1 整月累加），日报为时段内去重群数
const repliedRoomTitle = computed(() => (props.isMonthly ? '回复量(群·日)' : '回复量(群)'))
const groupReplyColumns = computed<DataTableColumns<GroupReplyStatsItem>>(() => [
  { title: '企微id', key: 'responder_wx_user_id', width: 200 },
  { title: '员工名', key: 'staff_name', width: 140, render: (r) => r.staff_name || '-' },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 110, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '发送消息总数', key: 'message_count', width: 120, render: (r) => String(r.message_count ?? 0) },
])

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('group-reply-stats', {
    ...props.exportLocate,
    department: departmentFilter.value || null,
    text: searchText.value.trim() || null,
  })
}
</script>

<template>
  <div>
    <section-header
      title="员工群回复统计（全群口径）"
      :subtitle="isMonthly ? '回复量口径：员工在群发送过消息即计入，每个自然日每个群记 1 次，整月累加' : undefined"
      :exporting="exporting"
      :export-disabled="!data || !data.length"
      @export="onExport"
    />
    <n-spin :show="loading">
      <n-empty v-if="!data || !data.length" description="暂无员工群回复统计" />
      <template v-else>
        <!-- 筛选工具条：部门 + 员工搜索 -->
        <div class="toolbar">
          <n-select v-model:value="departmentFilter" :options="departmentOptions" size="small" placeholder="部门筛选" style="width: 180px" :disabled="!allGroups.length" />
          <n-input v-model:value="searchText" size="small" clearable placeholder="搜索员工 / 企微id…" style="width: 220px" />
        </div>
        <template v-if="allGroups.length">
          <div v-for="group in filteredGroups" :key="group.departmentId" class="dept-group">
            <div class="dept-title">{{ group.departmentName }}</div>
            <n-data-table
              :columns="groupReplyColumns" :data="group.items"
              :bordered="false" :single-line="false" :pagination="false" size="small"
            />
          </div>
          <div v-if="!filteredGroups.length" class="filter-empty">无匹配数据</div>
        </template>
        <n-data-table
          v-else
          :columns="groupReplyColumns" :data="flatFiltered"
          :bordered="false" :single-line="false" :pagination="{ pageSize: 20 }" size="small"
        />
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
.dept-group { margin-bottom: 20px; }
.dept-group:last-child { margin-bottom: 0; }
.dept-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.filter-empty { padding: 12px 0; font-size: 13px; color: #9ca3af; }
</style>
