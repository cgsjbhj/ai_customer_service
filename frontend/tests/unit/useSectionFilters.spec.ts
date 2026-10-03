import { describe, expect, it } from 'vitest'
import { ref } from 'vue'
import { useClientFilters } from '@/views/chat-analysis/composables/useSectionFilters'

interface Row {
  group: string
  priority: 'P1' | 'P2' | 'P3'
  module: string
  text: string
}

const rows = ref<Row[]>([
  { group: 'AI组', priority: 'P1', module: '订单', text: '订单保存后不跳转配送中' },
  { group: 'AI组', priority: 'P2', module: '采购', text: '采购任务名称未同步' },
  { group: '交付组', priority: 'P1', module: '订单', text: '订单列表不支持全选' },
  { group: '待定', priority: 'P3', module: '打印', text: '打印重复出纸' },
])

describe('useClientFilters', () => {
  it('passes all rows when no filter applied', () => {
    const f = useClientFilters<Row>(rows, {
      chips: [
        { key: 'group', value: (r) => r.group },
        { key: 'priority', value: (r) => r.priority },
      ],
      text: (r) => [r.text],
    })
    expect(f.filtered.value).toHaveLength(4)
  })

  it('filters by a single chip (group)', () => {
    const f = useClientFilters<Row>(rows, { chips: [{ key: 'group', value: (r) => r.group }], text: (r) => [r.text] })
    f.setChip('group', 'AI组')
    expect(f.filtered.value).toHaveLength(2)
    expect(f.filtered.value.every((r) => r.group === 'AI组')).toBe(true)
  })

  it('combines multiple chips with AND semantics', () => {
    const f = useClientFilters<Row>(rows, {
      chips: [
        { key: 'group', value: (r) => r.group },
        { key: 'priority', value: (r) => r.priority },
      ],
      text: (r) => [r.text],
    })
    f.setChip('group', 'AI组')
    f.setChip('priority', 'P1')
    expect(f.filtered.value).toHaveLength(1)
    expect(f.filtered.value[0]?.module).toBe('订单')
  })

  it('matches text case-insensitively as substring and combines with chips', () => {
    const f = useClientFilters<Row>(rows, {
      chips: [{ key: 'module', value: (r) => r.module }],
      text: (r) => [r.text],
    })
    f.state.text = '订单'
    expect(f.filtered.value).toHaveLength(2)
    f.setChip('module', '采购')
    f.state.text = '订单'
    expect(f.filtered.value).toHaveLength(0)
  })

  it('resetFilters clears text and all chips', () => {
    const f = useClientFilters<Row>(rows, {
      chips: [{ key: 'group', value: (r) => r.group }],
      text: (r) => [r.text],
    })
    f.setChip('group', 'AI组')
    f.state.text = '订单'
    f.resetFilters()
    expect(f.filtered.value).toHaveLength(4)
    expect(f.state.text).toBe('')
  })

  it('chipOptions returns deduped non-empty values from rows', () => {
    const f = useClientFilters<Row>(rows, { chips: [{ key: 'module', value: (r) => r.module }] })
    // JS 默认 sort 按 UTF-16 码点：打(0x6253) < 订(0x8BA2) < 采(0x91C7)
    expect(f.chipOptions('module').sort()).toEqual(['打印', '订单', '采购'])
    expect(f.chipOptions('unknown-key')).toEqual([])
  })
})
