import { describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { useSectionState, type SectionKey } from '@/views/chat-analysis/composables/useSectionState'
import type { ModuleStatusData } from '@/api/modules/chat-analysis-report'

function makeLoaders(calls: Partial<Record<SectionKey, ReturnType<typeof vi.fn>>>) {
  return {
    overview: calls.overview ?? vi.fn().mockResolvedValue(undefined),
    behavior: calls.behavior ?? vi.fn().mockResolvedValue(undefined),
    staff: calls.staff ?? vi.fn().mockResolvedValue(undefined),
    groupReply: calls.groupReply ?? vi.fn().mockResolvedValue(undefined),
    volume: calls.volume ?? vi.fn().mockResolvedValue(undefined),
    requirement: calls.requirement ?? vi.fn().mockResolvedValue(undefined),
    demand: calls.demand ?? vi.fn().mockResolvedValue(undefined),
    service: calls.service ?? vi.fn().mockResolvedValue(undefined),
    product: calls.product ?? vi.fn().mockResolvedValue(undefined),
    timeout: calls.timeout ?? vi.fn().mockResolvedValue(undefined),
  }
}

describe('useSectionState', () => {
  it('defaults to overview and lazy loads only on first select (cached afterwards)', async () => {
    const overview = vi.fn().mockResolvedValue(undefined)
    const staff = vi.fn().mockResolvedValue(undefined)
    const state = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>(null),
      loaders: makeLoaders({ overview, staff }),
    })

    expect(state.activeSection.value).toBe('overview')
    state.ensureLoaded('overview')
    await Promise.resolve()
    expect(overview).toHaveBeenCalledTimes(1)

    // 再次选中已加载栏目 → 命中缓存不重复请求
    state.selectSection('overview')
    state.ensureLoaded('overview')
    await Promise.resolve()
    expect(overview).toHaveBeenCalledTimes(1)

    // 首次切换到 staff → 触发加载并切换选中
    state.selectSection('staff')
    await Promise.resolve()
    expect(staff).toHaveBeenCalledTimes(1)
    expect(state.activeSection.value).toBe('staff')

    // 切走再切回 → 不重复请求（缓存）
    state.selectSection('overview')
    state.selectSection('staff')
    await Promise.resolve()
    expect(staff).toHaveBeenCalledTimes(1)
  })

  it('skips loading for sections whose module-status signal is false (empty state)', async () => {
    const product = vi.fn().mockResolvedValue(undefined)
    const state = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>({
        overview: true, behavior: false, staff_timeliness: false, customer_volume: false,
        requirement: false, demand: false, service_quality: false, product_issues: false, timeout: false,
      }),
      loaders: makeLoaders({ product }),
    })

    state.selectSection('product')
    await Promise.resolve()
    expect(product).not.toHaveBeenCalled()
    expect(state.loaded.product).toBe(true)

    // demand 信号为 true 时正常加载（诉求内容分析恢复后受 module-status 门控）
    const demand = vi.fn().mockResolvedValue(undefined)
    const stateDemand = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>({
        overview: true, behavior: false, staff_timeliness: false, customer_volume: false,
        requirement: false, demand: true, service_quality: false, product_issues: false, timeout: false,
      }),
      loaders: makeLoaders({ demand }),
    })
    stateDemand.selectSection('demand')
    await Promise.resolve()
    expect(demand).toHaveBeenCalledTimes(1)

    // groupReply 无状态信号 → 恒在选中时加载（即使信号全 false）
    const groupReply = vi.fn().mockResolvedValue(undefined)
    const state2 = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>({
        overview: true, behavior: false, staff_timeliness: false, customer_volume: false,
        requirement: false, demand: false, service_quality: false, product_issues: false, timeout: false,
      }),
      loaders: makeLoaders({ groupReply }),
    })
    state2.selectSection('groupReply')
    await Promise.resolve()
    expect(groupReply).toHaveBeenCalledTimes(1)
  })

  it('resets caches and returns to overview on resetSections', async () => {
    const overview = vi.fn().mockResolvedValue(undefined)
    const state = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>(null),
      loaders: makeLoaders({ overview }),
    })
    state.selectSection('staff')
    await Promise.resolve()

    state.resetSections()
    expect(state.activeSection.value).toBe('overview')
    expect(state.loaded.staff).toBe(false)
    expect(state.loading.staff).toBe(false)

    // 重置后重新选中会再次加载（overview 此前从未选中过，reset 后首次触发）
    state.selectSection('overview')
    await Promise.resolve()
    expect(overview).toHaveBeenCalledTimes(1)
  })

  it('falls back loaded flag and calls onLoadError when loader rejects', async () => {
    const onError = vi.fn()
    const behavior = vi.fn().mockRejectedValue(new Error('boom'))
    const state = useSectionState({
      moduleStatus: ref<ModuleStatusData | null>(null),
      loaders: makeLoaders({ behavior }),
      onLoadError: onError,
    })

    state.selectSection('behavior')
    await Promise.resolve()
    await Promise.resolve()
    expect(state.loaded.behavior).toBe(false)
    expect(onError).toHaveBeenCalledTimes(1)
  })
})
