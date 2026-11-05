<script setup lang="ts">
import { computed } from 'vue'
import { NCollapse, NCollapseItem, NEmpty, NGrid, NGridItem, NSpin, NStatistic, NTag } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { formatMsgtime } from '../format'
import type { MinutesComment, MinutesData, MinutesItem, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: MinutesData | null
  loading: boolean
  isMonthly?: boolean
  exportLocate: ReportExportParams
}>()

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('minutes', props.exportLocate)
}

// 卡片流拍平：(组名, 成员名, 条目) 三元组列表
interface MinutesCard {
  groupName: string
  memberName: string
  item: MinutesItem
}
const cards = computed<MinutesCard[]>(() => {
  if (!props.data) return []
  const list: MinutesCard[] = []
  for (const group of props.data.groups ?? []) {
    for (const member of group.members ?? []) {
      for (const item of member.items ?? []) {
        list.push({ groupName: group.group_name || '-', memberName: member.staff_name || item.staff_name || '-', item })
      }
    }
  }
  return list
})

const zeroMembers = computed(() => props.data?.stats?.zero_submission_members ?? [])
const zeroLabel = computed(() => (props.isMonthly ? '零纪要人数' : '当日零纪要人数'))
const periodLabel = computed(() => (props.isMonthly ? '当月' : '当日'))

// 五段点评展示顺序与配色（口径与 WorkBuddy CSM 日报原型一致）
const COMMENT_SEGMENTS: { key: keyof MinutesComment; label: string; color: string }[] = [
  { key: 'problem_solution', label: '问题/方案', color: '#2d8cf0' },
  { key: 'today_work', label: '当日工作', color: '#7c3aed' },
  { key: 'boss_view', label: '老板视角', color: '#c026d3' },
  { key: 'anomaly', label: '异常', color: '#c47f0a' },
  { key: 'tip', label: '提示', color: '#18a058' },
]

// 纪要原文重组（逐字保留节内文本，空节跳过）
const ORIGINAL_SECTIONS: { key: keyof MinutesItem & string; header: string }[] = [
  { key: 'base_info', header: '一、基本信息' },
  { key: 'today_work', header: '二、今日重点工作内容' },
  { key: 'issues', header: '三、客户问题及方案' },
  { key: 'tomorrow_plan', header: '四、明日计划' },
]

function originalText(item: MinutesItem): string {
  return ORIGINAL_SECTIONS
    .map(({ key, header }) => {
      const text = String(item[key] ?? '').trim()
      return text ? `${header}\n${text}` : ''
    })
    .filter(Boolean)
    .join('\n\n')
}
</script>

<template>
  <div>
    <section-header title="实施 / 回访纪要" :exporting="exporting" :export-disabled="!data" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data" description="暂无数据" />
      <template v-else>
        <!-- 指标卡：实施纪要数 / 回访纪要数 / 参与人数 / 零纪要人数 -->
        <n-grid :cols="4" :x-gap="16" :y-gap="16" responsive="screen">
          <n-grid-item><n-statistic label="实施纪要数" :value="data.stats.impl_count" /></n-grid-item>
          <n-grid-item><n-statistic label="回访纪要数" :value="data.stats.visit_count" /></n-grid-item>
          <n-grid-item><n-statistic label="参与人数" :value="data.stats.member_count" /></n-grid-item>
          <n-grid-item><n-statistic :label="zeroLabel" :value="zeroMembers.length" /></n-grid-item>
        </n-grid>

        <!-- 提交情况汇总条（蓝底）：谁零纪要 -->
        <div v-if="zeroMembers.length" class="minutes-summary">
          <span class="ms-title">{{ periodLabel }}纪要提交情况：</span>
          已提交 {{ data.stats.member_count }} 人；
          <span class="ms-zero">未提交 {{ zeroMembers.length }} 人：{{ zeroMembers.map((z) => `${z.staff_name}（${z.group_name}）`).join('、') }}</span>
        </div>

        <!-- 纪要卡片流：每条一卡（类型标签 + 姓名（组）+ 基本信息要点 + 五段点评 + 折叠原文） -->
        <div class="minutes-cards">
          <div v-for="(card, idx) in cards" :key="idx" class="min-card">
            <div class="min-head">
              <n-tag :type="card.item.type === 'visit' ? 'success' : 'info'" size="small" round>
                {{ card.item.type_label || card.item.type }}
              </n-tag>
              <span class="min-name">{{ card.memberName }}（{{ card.groupName }}）</span>
              <n-tag v-if="card.item.dedup" size="small" :bordered="false" type="warning">当日重复，已合并</n-tag>
              <span class="min-time">{{ formatMsgtime(card.item.msgtime) }}</span>
            </div>
            <div v-if="card.item.base_info" class="min-base">{{ card.item.base_info }}</div>
            <template v-for="seg in COMMENT_SEGMENTS" :key="seg.key">
              <div
                v-if="card.item.comment && String(card.item.comment[seg.key] ?? '').trim()"
                class="mc-row"
              >
                <span class="mc-tag" :style="{ color: seg.color, background: `${seg.color}1a` }">{{ seg.label }}</span>
                <span class="mc-text">{{ card.item.comment?.[seg.key] }}</span>
              </div>
            </template>
            <n-collapse class="min-original" :display-directive="'show'">
              <n-collapse-item title="纪要正文（原文逐字）" name="original">
                <pre class="min-pre">{{ originalText(card.item) }}</pre>
              </n-collapse-item>
            </n-collapse>
          </div>
        </div>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
/* 蓝底提交情况汇总条 */
.minutes-summary {
  margin: 14px 0 4px;
  padding: 8px 12px;
  background: #ecf5ff;
  border: 1px solid #d6e6fb;
  border-radius: 4px;
  font-size: 13px;
  color: #1a4b8c;
  line-height: 1.9;
}
.ms-title { font-weight: 600; }
.ms-zero { color: #d03050; }

/* 卡片流 */
.minutes-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}
@media (max-width: 900px) {
  .minutes-cards { grid-template-columns: 1fr; }
}
.min-card {
  border: 1px solid #ececf0;
  border-radius: 6px;
  padding: 12px 14px;
  background: #fafbfc;
}
.min-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.min-name { font-size: 13.5px; font-weight: 600; color: #5b21b6; }
.min-time { margin-left: auto; font-size: 12px; color: #9ca3af; }
.min-base {
  margin-top: 8px;
  font-size: 12.5px;
  color: #4b5563;
  white-space: pre-wrap;
  word-break: break-word;
}
.mc-row { display: flex; gap: 8px; margin-top: 7px; font-size: 12.5px; line-height: 1.75; }
.mc-tag {
  flex: none;
  padding: 0 8px;
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.9;
  white-space: nowrap;
}
.mc-text { flex: 1; color: #374151; word-break: break-word; }
.min-original { margin-top: 8px; }
.min-pre {
  margin: 0;
  padding: 8px 10px;
  background: #f5f7f9;
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
  color: #374151;
}
</style>
