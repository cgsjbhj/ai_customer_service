import { computed, reactive, type ComputedRef, type Ref } from 'vue'

/**
 * 报告栏目客户端筛选：chips（单选，''=全部）+ 关键字搜索（大小写不敏感子串匹配）。
 *
 * 匹配口径与后端导出过滤一致（导出所见即所得）：
 * - 需求清单：chips = group / priority / module，text 匹配 问题汇总/提炼需求/客户名/模块
 * - LLM 栏目（服务效果/产品问题）：chips = category，text 匹配 描述/标题/员工
 * - 统计栏目（员工时效/群回复统计）：chips = department，text 匹配 员工名/企微id
 * - 客户咨询量 TOP：仅 text（客户名/企微id）
 */

export interface ChipField<T> {
  /** 筛选键（state.chips 中的字段名） */
  key: string
  /** 行 → 该字段取值（相等匹配 + 选项生成） */
  value: (row: T) => string
}

export interface ClientFilterState {
  text: string
  chips: Record<string, string>
}

export interface ClientFilters<T> {
  state: ClientFilterState
  /** 应用筛选后的行（原顺序保持） */
  filtered: ComputedRef<T[]>
  /** 设置单个 chip（'' = 全部） */
  setChip: (key: string, value: string) => void
  /** 从当前行数据生成某 chip 的去重非空选项 */
  chipOptions: (key: string) => string[]
  /** 重置全部筛选（关键字 + 所有 chips） */
  resetFilters: () => void
}

export function useClientFilters<T>(
  rows: Ref<T[]> | ComputedRef<T[]>,
  fields: { text?: (row: T) => Array<string | null | undefined>; chips?: ChipField<T>[] },
): ClientFilters<T> {
  const chipFields = fields.chips ?? []
  const state = reactive<ClientFilterState>({
    text: '',
    chips: Object.fromEntries(chipFields.map((f) => [f.key, ''])),
  })

  const filtered = computed<T[]>(() => {
    const source = rows.value ?? []
    const query = state.text.trim().toLowerCase()
    return source.filter((row) => {
      for (const f of chipFields) {
        const selected = state.chips[f.key]
        if (selected && f.value(row) !== selected) return false
      }
      if (query && fields.text) {
        const hit = fields.text(row).some((t) => (t ?? '').toString().toLowerCase().includes(query))
        if (!hit) return false
      }
      return true
    })
  })

  function setChip(key: string, value: string): void {
    if (key in state.chips) state.chips[key] = value
  }

  function chipOptions(key: string): string[] {
    const field = chipFields.find((f) => f.key === key)
    if (!field) return []
    const values = new Set<string>()
    for (const row of rows.value ?? []) {
      const v = field.value(row)
      if (v) values.add(v)
    }
    return [...values]
  }

  function resetFilters(): void {
    state.text = ''
    for (const k of Object.keys(state.chips)) state.chips[k] = ''
  }

  return { state, filtered, setChip, chipOptions, resetFilters }
}
