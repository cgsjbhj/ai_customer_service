import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, type VNodeChild } from 'vue'

const staffTimeliness = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), resolve: vi.fn(() => ({ href: '/chat-records' })) }),
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { warning: vi.fn(), info: vi.fn(), success: vi.fn(), error: vi.fn() },
  loadingBar: { start: vi.fn(), finish: vi.fn(), error: vi.fn() },
}))

vi.mock('@/api/modules/chat-analysis-report', () => ({
  SLOT_OPTIONS: [{ label: '白天', value: 'day' }],
  MONTHLY_EXPORT_MODULES: ['all', 'overview', 'staff-timeliness', 'group-reply-stats', 'timeout', 'behavior', 'customer-volume'],
  listReportDateSlots: vi.fn().mockResolvedValue([{ report_date: '2026-08-01', time_slot: 'day' }]),
  getMonthlyReportDates: vi.fn().mockResolvedValue([]),
  getModuleStatus: vi.fn().mockResolvedValue({
    overview: true, behavior: true, staff_timeliness: true, customer_volume: true, requirement: true,
    demand: false, service_quality: false, product_issues: false, timeout: true, minutes: false,
  }),
  getOverview: vi.fn().mockResolvedValue({
    total_turns: 9, avg_reply_seconds: 120, answered_count: 7, timeout_count: 2, timeout_rate: 0.25,
    unanswered_count: 1, customer_count: 5, staff_count: 2,
  }),
  getBehavior: vi.fn().mockResolvedValue(null),
  getStaffTimeliness: (...args: unknown[]) => staffTimeliness(...args),
  getCustomerVolume: vi.fn().mockResolvedValue({ items: [] }),
  getRequirements: vi.fn().mockResolvedValue(null),
  getDemand: vi.fn().mockResolvedValue(null),
  getServiceQuality: vi.fn().mockResolvedValue(null),
  getProductIssues: vi.fn().mockResolvedValue(null),
  getMinutes: vi.fn().mockResolvedValue(null),
  getTimeoutConversations: vi.fn().mockResolvedValue({ items: [], page: 1, page_size: 10, total: 0 }),
  getMonthlyTimeoutConversations: vi.fn().mockResolvedValue({ items: [], page: 1, page_size: 10, total: 0 }),
  exportReportModule: vi.fn().mockResolvedValue({ filename: 'chat_report_x.xlsx', content_base64: 'aGk=' }),
  getGroupReplyStats: vi.fn().mockResolvedValue({ items: [] }),
  pushReportShare: vi.fn().mockResolvedValue({ share_url: 'https://cos.example.com/report.html', reused: false }),
}))

import ChatAnalysisView from '@/views/chat-analysis/ChatAnalysisView.vue'
import * as api from '@/api/modules/chat-analysis-report'

const SlotStub = { template: '<div><slot /></div>' }
// DataTable stub：渲染每列 title（title 可为函数）+ 每行 render 输出
const DataTableStub = defineComponent({
  props: { columns: { type: Array, required: true }, data: { type: Array, required: true } },
  setup(props: { columns: Array<{ title?: (() => VNodeChild) | string }>; data: Array<Record<string, unknown>> }) {
    return () =>
      h('table', [
        h('thead', [
          h(
            'tr',
            props.columns.map((c, i) => h('th', { key: i }, [typeof c.title === 'function' ? c.title() : String(c.title ?? '')])),
          ),
        ]),
        h(
          'tbody',
          props.data.map((row, ri) =>
            h(
              'tr',
              { key: ri },
              props.columns.map((c, ci) => {
                const col = c as { key?: string; render?: (row: Record<string, unknown>) => VNodeChild }
                return h('td', { key: ci }, [col.render ? col.render(row) : String(row[col.key ?? ''] ?? '')])
              }),
            ),
          ),
        ),
      ])
  },
})
// RadioGroup/RadioButton 桩：捕获组级 update:value 处理器，按钮点击触发（模拟 v-model 切 Tab）
let updateRadioValue: ((value: string | number) => void) | null = null
const RadioGroupStub = {
  name: 'RadioGroup',
  setup(_: Record<string, unknown>, ctx: { slots: { default?: () => unknown }; attrs: Record<string, unknown> }) {
    updateRadioValue = ctx.attrs['onUpdate:value'] as ((v: string | number) => void) | null
    return () => ctx.slots.default?.()
  },
}
const RadioButtonStub = {
  name: 'RadioButton',
  props: { label: { type: [String, Number], default: '' }, value: { type: [String, Number], default: '' } },
  setup(props: { label: string | number; value: string | number }, ctx: { slots: { default?: () => unknown } }) {
    return () => h('button', { class: 'radio-btn', onClick: () => updateRadioValue?.(props.value) }, ctx.slots.default?.())
  },
}
// Input 桩：支持 v-model:value + 转发 blur / keyup（超时清单关键字搜索触发重新查询）
// inheritAttrs: false —— 显式转发事件，避免 attrs 自动 fallthrough 造成 keyup 双监听
// name 'Input' 与 naive-ui NButton 同理（naive 组件 name 无 N 前缀），供 stubs 按名匹配
const InputStub = defineComponent({
  // eslint-disable-next-line vue/no-reserved-component-names
  name: 'Input',
  inheritAttrs: false,
  props: { value: { type: [String, Number], default: '' }, placeholder: { type: String, default: '' } },
  emits: ['update:value'],
  setup(props: { value: string | number; placeholder: string }, ctx: { attrs: Record<string, unknown>; emit: (event: string, ...args: unknown[]) => void }) {
    return () =>
      h('input', {
        class: 'input-stub',
        value: String(props.value ?? ''),
        placeholder: props.placeholder,
        onInput: (e: Event) => ctx.emit('update:value', (e.target as HTMLInputElement).value),
        onBlur: () => (ctx.attrs.onBlur as (() => void) | undefined)?.(),
        onKeyup: (e: KeyboardEvent) => (ctx.attrs.onKeyup as ((e: KeyboardEvent) => void) | undefined)?.(e),
      })
  },
})
const SelectStub = {
  name: 'Select',
  props: { value: { type: [String, Number], default: null }, options: { type: Array, default: () => [] } },
  setup(props: { value: string | number | null }) {
    return () => h('div', { class: 'select-stub' }, String(props.value ?? ''))
  },
}

function mountView() {
  updateRadioValue = null
  return mount(ChatAnalysisView, {
    global: {
      stubs: {
        Button: SlotStub,
        Card: { props: ['title'], template: '<section>{{ title }}<slot /></section>' },
        DataTable: DataTableStub,
        Empty: { props: ['description'], template: '<div>{{ description }}</div>' },
        Grid: SlotStub,
        GridItem: SlotStub,
        Input: InputStub,
        Progress: SlotStub,
        RadioButton: RadioButtonStub,
        RadioGroup: RadioGroupStub,
        Select: SelectStub,
        Space: SlotStub,
        Spin: SlotStub,
        Statistic: { props: ['label', 'value'], template: '<div>{{ label }}:{{ value }}</div>' },
        Tag: SlotStub,
        Tooltip: { template: '<span><slot name="trigger" /><slot /></span>' },
      },
    },
  })
}

/** 点击左侧导航中标题包含指定文本的栏目 */
async function clickNav(wrapper: ReturnType<typeof mount>, titlePart: string): Promise<void> {
  const btn = wrapper.findAll('.nav-item').find((b) => b.text().includes(titlePart))
  expect(btn, `nav item containing "${titlePart}"`).toBeTruthy()
  await btn!.trigger('click')
  await flushPromises()
}

function paneOf(wrapper: ReturnType<typeof mount>, section: string): Element {
  const pane = wrapper.find(`.section-pane[data-section="${section}"]`)
  expect(pane.exists(), `pane [data-section=${section}]`).toBe(true)
  return pane.element
}

describe('ChatAnalysisView left-nav sections + lazy load', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    staffTimeliness.mockReset()
  })

  it('mounts loading only module-status + overview (lazy)', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: { coverage: {}, departments: [], unassigned_department_staffs: [] },
      shared: { coverage: {}, team: {}, individual_contrib: [] },
      unmatched_responders: [],
    })
    const wrapper = mountView()
    await flushPromises()

    expect(api.getModuleStatus).toHaveBeenCalledTimes(1)
    expect(api.getOverview).toHaveBeenCalledTimes(1)
    expect(staffTimeliness).not.toHaveBeenCalled()
    expect(api.getBehavior).not.toHaveBeenCalled()
    // 左导航渲染十一栏；无数据栏目（demand/service/product/minutes）带角标
    expect(wrapper.findAll('.nav-item').length).toBe(11)
    expect(wrapper.findAll('.nav-empty-badge').length).toBe(4)
    expect(wrapper.text()).toContain('一、一览图 KPI')
    expect(wrapper.text()).toContain('六、需求分析清单')
    expect(wrapper.text()).toContain('七、诉求内容分析')
    expect(wrapper.text()).toContain('十一、实施 / 回访纪要')
    // 内容区仅一览图可见
    expect(paneOf(wrapper, 'overview').style.display).not.toBe('none')
    expect(paneOf(wrapper, 'staff').style.display).toBe('none')
    wrapper.unmount()
  })

  it('formats float reply seconds without float tail (444.3s -> 8分钟)', async () => {
    vi.mocked(api.getOverview).mockResolvedValueOnce({
      total_turns: 9, avg_reply_seconds: 444.3, answered_count: 7, timeout_count: 2, timeout_rate: 0.25,
      unanswered_count: 1, customer_count: 5, staff_count: 2,
    })
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('平均回复:8分钟') // 分钟粒度向上取整：444.3s -> 8分钟
    expect(wrapper.text()).not.toContain('24.3000')
    wrapper.unmount()
  })

  it('switching nav to staff triggers load, renders dual track, and caches', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: {
        coverage: { total_event_count: 3, answered_count: 2, miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        departments: [{
          department_id: 1, department_name: '客服部',
          staffs: [{ staff_id: 1, staff_name: '张三', replied_room_count: 2, message_count: 20, avg_reply_seconds: 120, median_reply_seconds: 120, p90_reply_seconds: 150, timeout_count: 0, timeout_rate: 0, miss_count: 1 }],
        }],
        unassigned_department_staffs: [],
      },
      shared: {
        coverage: { total_event_count: 2, individual_contrib_count: 1, team_miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        team: { first_response_p50_seconds: 60, first_response_p90_seconds: 60, team_miss_count: 1, team_miss_rate: 0.5 },
        individual_contrib: [{ staff_id: 2, staff_name: '李四', replied_room_count: 1, first_response_count: 1, message_count: 5, avg_reply_seconds: 60, median_reply_seconds: 60, p90_reply_seconds: 60, timeout_count: 0, timeout_rate: 0 }],
      },
      unmatched_responders: [{ responder_wx_user_id: 'former', replied_room_count: 1, reply_count: 1, message_count: 0 }],
    })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '员工时效分布')
    expect(staffTimeliness).toHaveBeenCalledTimes(1)
    expect(paneOf(wrapper, 'staff').style.display).not.toBe('none')
    expect(paneOf(wrapper, 'overview').style.display).toBe('none')
    expect(wrapper.text()).toContain('独占组')
    expect(wrapper.text()).toContain('共享组')

    // 切走再切回：命中缓存不重复请求
    await clickNav(wrapper, '一览图')
    await clickNav(wrapper, '员工时效分布')
    expect(staffTimeliness).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('clicking a no-data section (module-status false) does not call its API', async () => {
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '产品 / 活动问题')
    expect(api.getProductIssues).not.toHaveBeenCalled()
    // 空态展示
    expect(paneOf(wrapper, 'product').style.display).not.toBe('none')
    wrapper.unmount()
  })

  it('renders overview bucket distribution table when buckets present', async () => {
    vi.mocked(api.getOverview).mockResolvedValueOnce({
      total_turns: 10, avg_reply_seconds: 100, answered_count: 8, timeout_count: 1, timeout_rate: 0.1,
      unanswered_count: 2, customer_count: 5, staff_count: 2,
      buckets: { under_1: 3, '1_5': 2, '5_15': 1, '15_30': 1, over_30: 1, unanswered: 2 },
    })
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('回复时长分桶分布')
    expect(wrapper.text()).toContain('<1分钟')
    expect(wrapper.text()).toContain('未回复')
    wrapper.unmount()
  })

  it('renders per-staff reply time bucket matrix (rows=staff, cols=time buckets, values=count)', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: {
        coverage: { total_event_count: 3, answered_count: 2, miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        departments: [{
          department_id: 1, department_name: '客服部',
          staffs: [{
            staff_id: 1, staff_name: '张三', replied_room_count: 2, message_count: 20, avg_reply_seconds: 120,
            median_reply_seconds: 120, p90_reply_seconds: 150,
            reply_time_buckets: { under_5: 2, '5_10': 0, '10_15': 1, '15_30': 0, over_30: 0 },
            timeout_count: 0, timeout_rate: 0, miss_count: 1,
          }],
        }],
        unassigned_department_staffs: [],
      },
      shared: {
        coverage: { total_event_count: 2, individual_contrib_count: 1, team_miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        team: { first_response_p50_seconds: 60, first_response_p90_seconds: 60, team_miss_count: 1, team_miss_rate: 0.5 },
        individual_contrib: [{
          staff_id: 2, staff_name: '李四', replied_room_count: 1, first_response_count: 1, message_count: 5,
          avg_reply_seconds: 60, median_reply_seconds: 60, p90_reply_seconds: 60,
          reply_time_buckets: { under_5: 1, '5_10': 0, '10_15': 0, '15_30': 0, over_30: 1 },
          timeout_count: 0, timeout_rate: 0,
        }],
      },
      unmatched_responders: [],
    })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '员工时效分布')
    const text = wrapper.text()
    expect(text).toContain('绑定员工回复时间细分（独占组）')
    expect(text).toContain('绑定员工回复时间细分（共享组 · 首响归属）')
    expect(text).toContain('0-5分')
    expect(text).toContain('30分+')
    expect(text).toContain('合计')
    // 张三独占矩阵行：部门 + 员工 + 5 分桶 + 合计（8 列），分桶值序列 2/0/1/0/0/3
    const rows = wrapper.findAll('tr')
    const zhangMatrix = rows.filter((r) => r.text().includes('张三')).find((r) => r.findAll('td').length === 8)
    expect(zhangMatrix).toBeTruthy()
    expect(zhangMatrix!.findAll('td').map((td) => td.text())).toEqual(['客服部', '张三', '2', '0', '1', '0', '0', '3'])
    wrapper.unmount()
  })

  it('switching nav to groupReply loads stats and renders per-department tables', async () => {
    vi.mocked(api.getGroupReplyStats).mockResolvedValueOnce({
      items: [
        { responder_wx_user_id: 'wx-a', staff_name: '王五', department_id: 201, department_name: '交付服务组', replied_room_count: 9, message_count: 50 },
        { responder_wx_user_id: 'wx-c', staff_name: '-', replied_room_count: 2, message_count: 6 },
        { responder_wx_user_id: 'wx-b', staff_name: '赵六', department_id: 101, department_name: '售后技术支持组', replied_room_count: 5, message_count: 20 },
      ],
    })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '员工群回复统计')
    expect(api.getGroupReplyStats).toHaveBeenCalledTimes(1)
    expect(api.getGroupReplyStats).toHaveBeenCalledWith('2026-08-01', 'day')
    const text = wrapper.text()
    // 部门id升序分表：售后技术支持组(101) → 交付服务组(201)，无部门归末尾「未分配部门」表
    expect(text.indexOf('售后技术支持组')).toBeLessThan(text.indexOf('交付服务组'))
    expect(text.indexOf('交付服务组')).toBeLessThan(text.indexOf('未分配部门'))
    expect(text).toContain('回复量(群)')
    expect(text).toContain('发送消息总数')
    wrapper.unmount()
  })

  it('timeout section loads on first select, refilters with page reset on keyword enter', async () => {
    vi.mocked(api.getTimeoutConversations).mockResolvedValue({
      items: [
        {
          id: 1, report_date: '2026-08-01', roomid: 'r1', room_name: '观麦1群', customer_wx_user_id: 'c1',
          question_msgid: 'q1', question_msgtime: 1754000000000, question_content: '怎么下单',
          reply_duration_seconds: 960, responder_type: 2, staff_name: '李四', is_timeout: true,
        },
      ],
      page: 1, page_size: 10, total: 1,
    })
    const wrapper = mountView()
    await flushPromises()
    expect(api.getTimeoutConversations).not.toHaveBeenCalled() // 未选中不加载

    await clickNav(wrapper, '超时会话清单')
    expect(api.getTimeoutConversations).toHaveBeenCalledTimes(1)
    expect(api.getTimeoutConversations).toHaveBeenCalledWith({
      report_date: '2026-08-01', time_slot: 'day', page: 1, page_size: 10,
      keyword: null, responder: null, status: null,
    })
    expect(wrapper.text()).toContain('观麦1群')
    expect(wrapper.text()).toContain('筛选结果 1 条')

    // 输入关键字回车 → 重新请求（筛选参数透传服务端）
    const input = wrapper.find('.section-pane[data-section="timeout"] input.input-stub')
    await input.setValue('楚禾鲜')
    await input.trigger('keyup', { key: 'Enter' })
    await flushPromises()
    expect(api.getTimeoutConversations).toHaveBeenCalledTimes(2)
    expect(api.getTimeoutConversations).toHaveBeenLastCalledWith({
      report_date: '2026-08-01', time_slot: 'day', page: 1, page_size: 10,
      keyword: '楚禾鲜', responder: null, status: null,
    })
    wrapper.unmount()
  })

  it('requirement section renders grouped items and customer click jumps to timeout with keyword', async () => {
    vi.mocked(api.getRequirements).mockResolvedValue({
      groups: [
        {
          group_name: 'AI组',
          items: [{
            issue_summary: '补录订单后状态不自动跳转配送中，分拣漏单',
            requirement: '订单保存/补录后按规则自动流转至配送中',
            priority: 'P1',
            module: '订单',
            customers: [
              { customer_name: '厦门好壶气贸易', customer_wx_user_id: 'wx-c1', roomid: 'r1', room_name: '（彭）厦门好壶气贸易&观麦实施' },
            ],
            evidence_message_ids: ['m1'],
          }],
        },
        {
          group_name: '待定',
          items: [{
            issue_summary: '打印重复出纸',
            requirement: '自动打印份数按配置生效并去重',
            priority: 'P3',
            module: '打印',
            customers: [],
            evidence_message_ids: ['m2'],
          }],
        },
      ],
      summary: { group_count: 2, item_count: 2, p1_count: 1, customer_count: 1 },
    })
    vi.mocked(api.getTimeoutConversations).mockResolvedValue({ items: [], page: 1, page_size: 10, total: 0 })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '需求分析清单')
    expect(api.getRequirements).toHaveBeenCalledWith('2026-08-01', 'day')
    const text = wrapper.text()
    expect(text).toContain('需求分析清单')
    expect(text).toContain('AI组')
    expect(text).toContain('待定')
    expect(text).toContain('需求项:2')
    expect(text).toContain('P1 需求:1')
    expect(text).toContain('订单保存/补录后按规则自动流转至配送中')
    // 筛选工具条：组/优先级/模块 chips + 搜索 + 计数
    expect(text).toContain('优先级：')
    expect(text).toContain('模块：')
    expect(text).toContain('筛选结果 2 项')

    // 点击客户名 → 切到超时会话清单并按该客户筛选（keyword 注入服务端请求）
    const custTag = wrapper.find('.cust-tag')
    expect(custTag.exists()).toBe(true)
    await custTag.trigger('click')
    await flushPromises()
    expect(paneOf(wrapper, 'timeout').style.display).not.toBe('none')
    expect(api.getTimeoutConversations).toHaveBeenCalledWith({
      report_date: '2026-08-01', time_slot: 'day', page: 1, page_size: 10,
      keyword: '厦门好壶气贸易', responder: null, status: null,
    })
    wrapper.unmount()
  })

  it('requirement client-side chips filter items within groups', async () => {
    vi.mocked(api.getRequirements).mockResolvedValue({
      groups: [
        { group_name: 'AI组', items: [
          { issue_summary: '问题A', requirement: '需求A', priority: 'P1', module: '订单', customers: [], evidence_message_ids: ['m1'] },
          { issue_summary: '问题B', requirement: '需求B', priority: 'P2', module: '采购', customers: [], evidence_message_ids: ['m2'] },
        ] },
        { group_name: '交付组', items: [
          { issue_summary: '问题C', requirement: '需求C', priority: 'P1', module: '订单', customers: [], evidence_message_ids: ['m3'] },
        ] },
      ],
      summary: { group_count: 2, item_count: 3, p1_count: 2, customer_count: 0 },
    })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '需求分析清单')
    expect(wrapper.text()).toContain('筛选结果 3 项')

    // 点击优先级 chip P1 → 仅 P1 项
    const p1Chip = wrapper.findAll('.section-pane[data-section="requirement"] .chip').find((c) => c.text() === 'P1')
    expect(p1Chip).toBeTruthy()
    await p1Chip!.trigger('click')
    expect(wrapper.text()).toContain('筛选结果 2 项')
    expect(wrapper.text()).toContain('需求A')
    expect(wrapper.text()).not.toContain('需求B')
    wrapper.unmount()
  })

  it('export-all button and section export button call the unified export endpoint', async () => {
    const wrapper = mountView()
    await flushPromises()

    // 页面级「导出全部」
    const exportAllBtn = wrapper.findAll('div').filter((d) => d.text() === '导出全部').pop()
    expect(exportAllBtn).toBeTruthy()
    await exportAllBtn!.trigger('click')
    await flushPromises()
    expect(api.exportReportModule).toHaveBeenCalledWith('all', { report_date: '2026-08-01', time_slot: 'day' })

    // 栏目级导出（一览图）
    api.exportReportModule.mockClear()
    const sectionExport = wrapper.find('.section-pane[data-section="overview"] div')
    const btn = wrapper.findAll('.section-pane[data-section="overview"] div').filter((d) => d.text() === '导出').pop()
    expect(btn).toBeTruthy()
    await btn!.trigger('click')
    await flushPromises()
    expect(api.exportReportModule).toHaveBeenCalledWith('overview', { report_date: '2026-08-01', time_slot: 'day' })
    void sectionExport
    wrapper.unmount()
  })

  it('share push button pushes link, copies to clipboard and toasts success', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const { message } = await import('@/plugins/naive-ui')
    const wrapper = mountView()
    await flushPromises()

    const matches = wrapper.findAll('div').filter((d) => d.text() === '分享推送（企微）')
    const btn = matches[matches.length - 1]
    expect(btn).toBeTruthy()
    await btn!.trigger('click')
    await flushPromises()

    expect(api.pushReportShare).toHaveBeenCalledTimes(1)
    expect(api.pushReportShare).toHaveBeenCalledWith('2026-08-01', 'day')
    expect(writeText).toHaveBeenCalledWith('https://cos.example.com/report.html')
    expect(message.success).toHaveBeenCalledWith('分享链接已推送至企微，并复制到剪贴板')
    wrapper.unmount()
  })

  it('switching to monthly tab renders six sections without LLM sections and queries slot=month', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([
      { report_month: '2026-08', report_date: '2026-08-31' },
    ])
    staffTimeliness.mockResolvedValue({
      exclusive: {
        coverage: { total_event_count: 1, answered_count: 1, miss_count: 0, bot_event_count: 0, unmatched_staff_event_count: 0 },
        departments: [{
          department_id: 1, department_name: '客服部',
          staffs: [{ staff_id: 1, staff_name: '张三', replied_room_count: 30, message_count: 300, avg_reply_seconds: 120, median_reply_seconds: 120, p90_reply_seconds: 150, timeout_count: 0, timeout_rate: 0, miss_count: 0 }],
        }],
        unassigned_department_staffs: [],
      },
      shared: { coverage: {}, team: {}, individual_contrib: [] },
      unmatched_responders: [],
    })
    const wrapper = mountView()
    await flushPromises()

    const tabs = wrapper.findAll('button.radio-btn')
    expect(tabs.length).toBe(2)
    expect(tabs[0].text()).toBe('日报')
    expect(tabs[1].text()).toBe('月报')

    await tabs[1].trigger('click')
    await flushPromises()
    expect(api.getMonthlyReportDates).toHaveBeenCalledTimes(1)
    expect(api.getModuleStatus).toHaveBeenCalledWith('2026-08-31', 'month')
    expect(api.getOverview).toHaveBeenCalledWith('2026-08-31', 'month')

    // 切到员工时效栏目（懒加载）→ 月报口径列标题渲染
    await clickNav(wrapper, '员工时效分布')

    // 月报左导航七栏；LLM 栏目（需求清单/服务效果/产品问题）不出现
    const navText = wrapper.find('.section-nav').text()
    expect(wrapper.findAll('.nav-item').length).toBe(7)
    expect(navText).toContain('一、一览图 KPI')
    expect(navText).toContain('四、超时会话清单（白天）')
    expect(navText).toContain('六、客户咨询量 TOP')
    expect(navText).toContain('七、实施 / 回访纪要')
    expect(navText).not.toContain('需求分析清单')
    expect(navText).not.toContain('服务效果分析')
    expect(navText).not.toContain('产品 / 活动问题')
    // 月报超时清单带口径注记；群回复统计带群·日口径
    expect(wrapper.text()).toContain('仅统计白天(09:00-18:30)时段')
    expect(wrapper.text()).toContain('回复量(群·日)')
    // 导出全部走月报定位
    api.exportReportModule.mockClear()
    const exportAllBtn = wrapper.findAll('div').filter((d) => d.text() === '导出全部').pop()
    await exportAllBtn!.trigger('click')
    await flushPromises()
    expect(api.exportReportModule).toHaveBeenCalledWith('all', { report_month: '2026-08' })
    wrapper.unmount()
  })

  it('monthly timeout section calls monthly endpoint with report_month', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([
      { report_month: '2026-08', report_date: '2026-08-31' },
    ])
    vi.mocked(api.getMonthlyTimeoutConversations).mockResolvedValue({
      items: [
        {
          id: 1, report_date: '2026-08-01', roomid: 'r1', room_name: '观麦1群', customer_wx_user_id: 'c1',
          question_msgid: 'q1', question_msgtime: 1754000000000, question_content: '怎么下单',
          reply_duration_seconds: 960, responder_type: 2, staff_name: '李四', is_timeout: true,
        },
      ],
      page: 1, page_size: 10, total: 1,
    })
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('button.radio-btn')[1].trigger('click')
    await flushPromises()
    await clickNav(wrapper, '超时会话清单')

    expect(api.getMonthlyTimeoutConversations).toHaveBeenCalledWith({
      report_month: '2026-08', page: 1, page_size: 10, keyword: null, responder: null, status: null,
    })
    expect(api.getTimeoutConversations).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('观麦1群')
    wrapper.unmount()
  })

  it('monthly tab with no monthly reports shows empty state and keeps daily intact', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([])
    const wrapper = mountView()
    await flushPromises()

    const tabs = wrapper.findAll('button.radio-btn')
    await tabs[1].trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('暂无已生成的月报')
    expect(api.getModuleStatus).not.toHaveBeenCalledWith('2026-08-31', 'month')

    // 切回日报：恢复日报选中值并重新加载；日报栏目集含需求分析清单与诉求内容分析（并存）
    api.getModuleStatus.mockClear()
    await wrapper.findAll('button.radio-btn')[0].trigger('click')
    await flushPromises()
    expect(api.getModuleStatus).toHaveBeenCalledWith('2026-08-01', 'day')
    expect(wrapper.find('.section-nav').text()).toContain('六、需求分析清单')
    expect(wrapper.find('.section-nav').text()).toContain('七、诉求内容分析')
    wrapper.unmount()
  })

  it('daily view renders both requirement and demand sections', async () => {
    const wrapper = mountView()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('需求分析清单')
    expect(text).toContain('诉求内容分析')
    wrapper.unmount()
  })

  it('demand section renders grouped items and category chips filter groups', async () => {
    vi.mocked(api.getModuleStatus).mockResolvedValue({
      overview: true, behavior: true, staff_timeliness: true, customer_volume: true, requirement: true,
      demand: true, service_quality: false, product_issues: false, timeout: true,
    })
    vi.mocked(api.getDemand).mockResolvedValue({
      groups: [
        {
          group_name: 'AI组',
          items: [
            { category: 'consultation', category_label: '咨询', title: '咨询A', detail: 'd1', customer_name: '客户A', roomid: 'r1', room_name: '群一', owner_group: 'AI组', evidence_message_ids: ['m1'] },
          ],
        },
        {
          group_name: '未绑定',
          items: [
            { category: 'complaint', category_label: '投诉', title: '投诉B', detail: 'd2', customer_name: '客户B', roomid: 'r2', room_name: '群二', owner_group: '未绑定', evidence_message_ids: ['m2'] },
          ],
        },
      ],
      topics: [{ topic: '物流', count: 2, sample_question: '何时发货' }],
      top_questions: [{ question: '何时到账', count: 1 }],
      summary: { group_count: 2, item_count: 2, category_counts: { 咨询: 1, 投诉: 1 }, unbound_count: 1 },
    })
    const wrapper = mountView()
    await flushPromises()

    await clickNav(wrapper, '诉求内容分析')
    await flushPromises()
    expect(api.getDemand).toHaveBeenCalledWith('2026-08-01', 'day')

    const pane = wrapper.find('.section-pane[data-section="demand"]')
    const text = pane.text()
    expect(text).toContain('AI组')
    expect(text).toContain('未绑定')
    expect(text).toContain('咨询A')
    expect(text).toContain('投诉B')
    expect(text).toContain('主题分布')
    expect(text).toContain('物流')

    // 分类筛选=咨询 → 仅 AI组 组块（未绑定组块连同组标题整体隐藏）
    const consultChip = pane.findAll('.chip').find((c) => c.text() === '咨询')
    expect(consultChip).toBeTruthy()
    await consultChip!.trigger('click')
    await flushPromises()
    expect(pane.text()).toContain('咨询A')
    expect(pane.text()).not.toContain('投诉B')
    const groupRowTexts = pane.findAll('.group-row').map((r) => r.text())
    expect(groupRowTexts.some((t) => t.includes('未绑定'))).toBe(false)
    wrapper.unmount()
  })
})
