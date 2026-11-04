/**
 * 聊天分析报告共享格式化工具与标签映射（各栏目组件共用，纯函数无状态）
 */

// ── 时间/时长格式化 ──────────────────────────────────
export function formatMsgtime(ms: number | null): string {
  if (!ms) return '-'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

// 时长统一分钟粒度展示（不出现秒）：不足 1 分钟 →「<1分钟」，其余向上取整到分钟，满 1 小时 →「X时Y分」。
// 后端返回浮点秒，先整体四舍五入到整数秒再做换算，避免浮点尾数。
export function formatDuration(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return '未回复'
  const total = Math.round(sec)
  if (total < 60) return '<1分钟'
  const minutes = Math.ceil(total / 60)
  if (minutes < 60) return `${minutes}分钟`
  return `${Math.floor(minutes / 60)}时${minutes % 60}分`
}

export function formatRate(rate: number | undefined): string {
  if (rate === null || rate === undefined) return '0%'
  return `${Math.round(rate * 100)}%`
}

// ── 分位数指标说明（表头 / 统计卡 hover 提示） ──────────
export const P50_TIP = 'P50（中位数）：50% 的会话等待时间不超过该值，反映典型等待水平'
export const P90_TIP = 'P90：90% 的会话等待时间不超过该值，反映最差 10% 客户的长尾等待体验'

// ── 标签/类别映射 ────────────────────────────────────
export const slotLabels: Record<string, string> = {
  morning: '上午(6-12)', afternoon: '下午(12-18)', evening: '晚间(18-24)', night: '夜间(0-6)',
}
export const productKindLabels: Record<string, string> = {
  product_pain: '产品痛点', activity_bug: '活动bug',
  copy_ambiguity: '文案歧义', feature_gap: '功能缺失',
}
export const serviceCatLabels: Record<string, string> = {
  unresolved: '未解决', repeat_question: '重复追问', vague_answer: '回答含糊',
  shirk: '推诿', knowledge_gap: '知识盲区', slow_handling: '处理慢',
}
export const severityType: Record<string, 'success' | 'warning' | 'error'> = {
  low: 'success', medium: 'warning', high: 'error',
}
export const priorityType: Record<string, 'error' | 'warning' | 'default'> = {
  P1: 'error', P2: 'warning', P3: 'default',
}
