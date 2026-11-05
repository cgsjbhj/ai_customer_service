import { reactive, ref, type Ref } from 'vue'
import type { ModuleStatusData } from '@/api/modules/chat-analysis-report'

/**
 * 报告栏目导航状态：当前选中栏目、按需懒加载缓存、module-status 门控与重置语义。
 *
 * 懒加载语义（与左侧导航布局配套）：
 * - 栏目首次被选中时才执行加载器；已加载栏目命中缓存不重复请求
 * - module-status 标记无数据的栏目：选中即置为已加载（展示空态），不发起业务请求
 * - 无状态信号的栏目（groupReply：报告未生成时端点返回空列表）恒在选中时加载
 * - 切换报告日期/时段/报告类型时调用 resetSections 清空缓存并回到默认栏目 overview
 */
export type SectionKey =
  | 'overview'
  | 'behavior'
  | 'staff'
  | 'groupReply'
  | 'volume'
  | 'requirement'
  | 'demand'
  | 'service'
  | 'product'
  | 'timeout'
  | 'minutes'

export const SECTION_KEYS: SectionKey[] = [
  'overview', 'behavior', 'staff', 'groupReply', 'volume', 'requirement', 'demand', 'service', 'product', 'timeout', 'minutes',
]

const DEFAULT_SECTION: SectionKey = 'overview'

// module-status 信号键映射；groupReply 无信号（恒在选中时加载）
const STATUS_KEY_OF: Partial<Record<SectionKey, keyof ModuleStatusData>> = {
  overview: 'overview',
  behavior: 'behavior',
  staff: 'staff_timeliness',
  volume: 'customer_volume',
  requirement: 'requirement',
  demand: 'demand',
  service: 'service_quality',
  product: 'product_issues',
  timeout: 'timeout',
  minutes: 'minutes',
}

function blankRecord(): Record<SectionKey, boolean> {
  return Object.fromEntries(SECTION_KEYS.map((k) => [k, false])) as Record<SectionKey, boolean>
}

export interface SectionStateOptions {
  /** module-status 信号（null 表示尚未获取：此时不跳过任何栏目） */
  moduleStatus: Ref<ModuleStatusData | null>
  /** 各栏目数据加载器（内部不管理 loading 标志，由本组合函数统一设置） */
  loaders: Record<SectionKey, () => Promise<void>>
  /** 加载失败回调（回退 loaded 标记供重试 + 提示用户） */
  onLoadError?: () => void
}

export function useSectionState(options: SectionStateOptions) {
  const { moduleStatus, loaders, onLoadError } = options
  const activeSection = ref<SectionKey>(DEFAULT_SECTION)
  const loaded = reactive<Record<SectionKey, boolean>>(blankRecord())
  const loading = reactive<Record<SectionKey, boolean>>(blankRecord())

  async function runSection(key: SectionKey): Promise<void> {
    loaded[key] = true
    loading[key] = true
    try {
      await loaders[key]()
    } catch {
      loaded[key] = false
      onLoadError?.()
    } finally {
      loading[key] = false
    }
  }

  /** 栏目按需加载入口：已加载跳过；无数据信号命中直接置空态；否则执行加载器 */
  function ensureLoaded(key: SectionKey): void {
    if (loaded[key]) return
    const statusKey = STATUS_KEY_OF[key]
    if (statusKey && moduleStatus.value && !moduleStatus.value[statusKey]) {
      loaded[key] = true
      return
    }
    void runSection(key)
  }

  /** 切换到指定栏目并按需加载 */
  function selectSection(key: SectionKey): void {
    activeSection.value = key
    ensureLoaded(key)
  }

  /** 重置：清空全部栏目缓存与加载标志，回到默认栏目（overview） */
  function resetSections(): void {
    for (const k of SECTION_KEYS) {
      loaded[k] = false
      loading[k] = false
    }
    activeSection.value = DEFAULT_SECTION
  }

  return { activeSection, loaded, loading, selectSection, ensureLoaded, resetSections }
}
