/**
 * KnowledgeView 知识库页单测（change: knowledge-qa-manage, 任务 7.1b）
 *
 * 验证（design D4/D6/D10）：
 * 1. 新增 QA 对话框（D6）：问题/回答双框 + show-count/maxlength（500/5000, D10）；
 *    空提交拦截不调 API；填齐提交走 createKnowledge 并刷新列表；失败弹错误提示且对话框保持
 * 2. 编辑表单智能切换（D6）：row.question 非空 → QA 双框（带计数与上限）；
 *    question 为空 → 纯文本单框（original_text 无新上限, D10）；两形态切换无残留
 * 3. 提交互斥（D4）：QA 载荷无 original_text 键；纯文本载荷无 question/answer 键
 *
 * 策略沿用 ImplementationGroupView.spec.ts：mock knowledge API 与 naive-ui 离散 message；
 * DataTable/Modal/Grid 用轻量桩（Modal 桩渲染在 wrapper 内避免 teleport），
 * NInput 保持真实组件以断言 maxlength 属性与 show-count 计数。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, type VNodeChild } from 'vue'

const knowledgeApi = vi.hoisted(() => ({
  mockCreate: vi.fn(),
  mockList: vi.fn(),
  mockUpdate: vi.fn(),
  mockSetStatus: vi.fn(),
  mockDelete: vi.fn(),
  mockImport: vi.fn(),
}))

vi.mock('@/api/modules/knowledge', () => ({
  createKnowledge: knowledgeApi.mockCreate,
  listKnowledge: knowledgeApi.mockList,
  updateKnowledge: knowledgeApi.mockUpdate,
  setKnowledgeStatus: knowledgeApi.mockSetStatus,
  deleteKnowledge: knowledgeApi.mockDelete,
  importKnowledge: knowledgeApi.mockImport,
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}))

import KnowledgeView from '@/views/knowledge/KnowledgeView.vue'
import type { KnowledgeItem } from '@/api/modules/knowledge'
import { message } from '@/plugins/naive-ui'

const SlotStub = { template: '<div><slot /></div>' }
// DataTable 桩：渲染每列 title + 每行 render 输出（列 render 产生的 NButton 为真实组件）
const DataTableStub = defineComponent({
  props: { columns: { type: Array, required: true }, data: { type: Array, required: true } },
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  setup(props: { columns: Array<any>; data: Array<Record<string, unknown>> }) {
    return () =>
      h('table', { class: 'data-table-stub' }, [
        h('thead', [
          h(
            'tr',
            props.columns.map((c: { title?: string }, i: number) =>
              h('th', { key: i }, String(c.title ?? '')),
            ),
          ),
        ]),
        h(
          'tbody',
          props.data.map((row, ri) =>
            h(
              'tr',
              { key: ri },
              props.columns.map(
                (
                  c: { key?: string; render?: (row: Record<string, unknown>) => VNodeChild },
                  ci: number,
                ) =>
                  h('td', { key: ci }, [c.render ? c.render(row) : String(row[c.key ?? ''] ?? '')]),
              ),
            ),
          ),
        ),
      ])
  },
})
// Modal 桩：show 为真时渲染默认与底部插槽（保持在 wrapper 内，避免 teleport）
const ModalStub = {
  props: ['show', 'title'],
  template: '<div v-if="show" class="modal-stub"><slot /><slot name="footer" /></div>',
}
// n-text 依赖 vite 插件自动导入, 测试环境未注册, 按既有惯例（BindingSyncReviewView.spec）桩化
const TextStub = { template: '<span><slot /></span>' }

const QA_ROW: KnowledgeItem = {
  id: 1,
  file_name: '手工录入',
  line_number: 0,
  uploader: 'tester',
  upload_time: 1760000000000,
  last_modified_time: 1760000000000,
  upload_source: 2,
  file_type: 'qa',
  knowledge_base_id: 'default',
  content_md5: 'md5-qa',
  business_module: 'billing',
  status: 1,
  original_text: '如何退货？\n进入订单详情页申请退货',
  answer: '进入订单详情页申请退货',
  question: '如何退货？',
  content_size: 17,
  recall_count: 3,
  hotness: 2,
  created_at: '2026-01-01 00:00:00',
  updated_at: '2026-01-01 00:00:00',
}

const TEXT_ROW: KnowledgeItem = {
  ...QA_ROW,
  id: 2,
  file_name: 'doc.txt',
  file_type: 'txt',
  upload_source: 1,
  content_md5: 'md5-text',
  business_module: '',
  original_text: '纯文本知识内容',
  answer: '',
  question: '',
  recall_count: 1,
  hotness: 0,
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SetupState = any

function mountView(items: KnowledgeItem[] = [QA_ROW, TEXT_ROW]) {
  knowledgeApi.mockList.mockResolvedValue({ items, next_cursor: null, page_size: 20 })
  const wrapper = mount(KnowledgeView, {
    global: {
      stubs: {
        Card: SlotStub,
        Grid: SlotStub,
        GridItem: SlotStub,
        DataTable: DataTableStub,
        Modal: ModalStub,
        'n-text': TextStub,
      },
    },
  })
  return flushPromises().then(() => {
    const setup = wrapper.vm.$.setupState as SetupState
    return { wrapper, setup }
  })
}

function buttonsWithText(wrapper: VueWrapper, text: string) {
  return wrapper.findAll('button').filter((b) => b.text().trim() === text)
}

async function clickButton(wrapper: VueWrapper, text: string): Promise<void> {
  const btn = buttonsWithText(wrapper, text)[0]
  expect(btn, `button containing "${text}"`).toBeTruthy()
  await btn!.trigger('click')
  await flushPromises()
}

function modal(wrapper: VueWrapper) {
  return wrapper.find('.modal-stub')
}

function modalTextareas(wrapper: VueWrapper) {
  return wrapper.findAll('.modal-stub textarea')
}

function maxlengthOf(ta: { element: Element }): string | null {
  return ta.element.getAttribute('maxlength')
}

beforeEach(() => {
  vi.clearAllMocks()
  knowledgeApi.mockCreate.mockResolvedValue({ ...QA_ROW, id: 101 })
  knowledgeApi.mockUpdate.mockResolvedValue(QA_ROW)
})

describe('KnowledgeView 新增 QA 对话框（design D6/D10）', () => {
  it('打开后为问题/回答双框, maxlength 500/5000 且 show-count 计数生效', async () => {
    const { wrapper } = await mountView()

    await clickButton(wrapper, '新增 QA')
    const modalEl = modal(wrapper)
    expect(modalEl.exists()).toBe(true)
    expect(modalEl.text()).toContain('请输入问题')

    const tas = modalTextareas(wrapper)
    expect(tas).toHaveLength(2)
    expect(maxlengthOf(tas[0])).toBe('500')
    expect(maxlengthOf(tas[1])).toBe('5000')
    // show-count 渲染「当前字数 / 上限」计数（\b 避免被 5000 前缀误匹配）
    expect(modalEl.text()).toMatch(/\/ 500\b/)
    expect(modalEl.text()).toMatch(/\/ 5000\b/)
    expect(modalEl.text()).toContain('问题')
    expect(modalEl.text()).toContain('回答')

    wrapper.unmount()
  })

  it('两框为空提交被拦截, 依次提示问题/回答, 不调 createKnowledge', async () => {
    const { wrapper } = await mountView()

    await clickButton(wrapper, '新增 QA')
    await clickButton(wrapper, '确认新增')
    expect(vi.mocked(message.warning)).toHaveBeenCalledWith('请输入问题')
    expect(knowledgeApi.mockCreate).not.toHaveBeenCalled()

    await modalTextareas(wrapper)[0].setValue('如何开发票？')
    await clickButton(wrapper, '确认新增')
    expect(vi.mocked(message.warning)).toHaveBeenCalledWith('请输入回答')
    expect(knowledgeApi.mockCreate).not.toHaveBeenCalled()
    expect(vi.mocked(message.success)).not.toHaveBeenCalled()

    wrapper.unmount()
  })

  it('填齐提交走 createKnowledge, 成功后关闭对话框并刷新列表', async () => {
    const { wrapper } = await mountView()
    expect(knowledgeApi.mockList).toHaveBeenCalledTimes(1)

    await clickButton(wrapper, '新增 QA')
    await modalTextareas(wrapper)[0].setValue('如何开发票？')
    await modalTextareas(wrapper)[1].setValue('进入订单详情页点击开票')
    await clickButton(wrapper, '确认新增')

    expect(knowledgeApi.mockCreate).toHaveBeenCalledTimes(1)
    expect(knowledgeApi.mockCreate).toHaveBeenCalledWith({
      question: '如何开发票？',
      answer: '进入订单详情页点击开票',
      knowledge_base_id: 'default',
      business_module: undefined,
    })
    expect(vi.mocked(message.success)).toHaveBeenCalledWith('新增成功')
    expect(modal(wrapper).exists()).toBe(false)
    expect(knowledgeApi.mockList).toHaveBeenCalledTimes(2) // 首载 + 新增成功后 load(true)

    wrapper.unmount()
  })

  it('提交失败（如内容重复）弹错误提示, 对话框保持打开且不刷新列表', async () => {
    knowledgeApi.mockCreate.mockRejectedValueOnce({ response: { data: { msg: '内容重复' } } })
    const { wrapper } = await mountView()

    await clickButton(wrapper, '新增 QA')
    await modalTextareas(wrapper)[0].setValue('如何开发票？')
    await modalTextareas(wrapper)[1].setValue('进入订单详情页点击开票')
    await clickButton(wrapper, '确认新增')

    expect(vi.mocked(message.error)).toHaveBeenCalledWith('内容重复')
    expect(modal(wrapper).exists()).toBe(true)
    expect(knowledgeApi.mockList).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })
})

describe('KnowledgeView 编辑表单智能切换（design D6）', () => {
  it('QA 行（question 非空）打开编辑：双框 + maxlength/计数 + 回填原值', async () => {
    const { wrapper, setup } = await mountView()

    await buttonsWithText(wrapper, '编辑')[0].trigger('click') // 第 1 行 = QA_ROW
    await flushPromises()

    expect(setup.editIsQa).toBe(true)
    const modalEl = modal(wrapper)
    const tas = modalTextareas(wrapper)
    expect(tas).toHaveLength(2)
    expect(maxlengthOf(tas[0])).toBe('500')
    expect(maxlengthOf(tas[1])).toBe('5000')
    expect(modalEl.text()).toMatch(/\/ 500\b/)
    expect(modalEl.text()).toMatch(/\/ 5000\b/)
    expect((tas[0].element as HTMLTextAreaElement).value).toBe('如何退货？')
    expect((tas[1].element as HTMLTextAreaElement).value).toBe('进入订单详情页申请退货')
    expect(modalEl.text()).toContain('问题')
    expect(modalEl.text()).toContain('回答')
    expect(modalEl.text()).not.toContain('原始文本') // 单框分支未渲染

    wrapper.unmount()
  })

  it('纯文本行（question 为空）打开编辑：单 original_text 框, 不加新上限', async () => {
    const { wrapper, setup } = await mountView()

    await buttonsWithText(wrapper, '编辑')[1].trigger('click') // 第 2 行 = TEXT_ROW
    await flushPromises()

    expect(setup.editIsQa).toBe(false)
    const modalEl = modal(wrapper)
    const tas = modalTextareas(wrapper)
    expect(tas).toHaveLength(1)
    expect(maxlengthOf(tas[0])).toBeNull() // D10: 纯文本形态不加新上限
    expect(modalEl.text()).not.toMatch(/\/ \d/) // 无 show-count 计数
    expect((tas[0].element as HTMLTextAreaElement).value).toBe('纯文本知识内容')
    expect(modalEl.text()).toContain('原始文本')
    expect(modalEl.text()).not.toContain('问题')
    expect(modalEl.text()).not.toContain('回答')

    wrapper.unmount()
  })

  it('形态切换无残留（QA 行 → 纯文本行）: editForm 按新行重置', async () => {
    const { wrapper, setup } = await mountView()

    await buttonsWithText(wrapper, '编辑')[0].trigger('click')
    await flushPromises()
    expect(setup.editIsQa).toBe(true)

    await clickButton(wrapper, '取消') // 模拟真实操作: 关闭对话框后再编辑另一行
    expect(modal(wrapper).exists()).toBe(false)
    await buttonsWithText(wrapper, '编辑')[1].trigger('click')
    await flushPromises()

    const tas = modalTextareas(wrapper)
    expect(tas).toHaveLength(1)
    expect((tas[0].element as HTMLTextAreaElement).value).toBe('纯文本知识内容')
    expect(setup.editForm.question).toBe('')
    expect(setup.editForm.answer).toBe('')
    expect(setup.editForm.original_text).toBe('纯文本知识内容')
    expect(setup.editForm.id).toBe(TEXT_ROW.id)

    wrapper.unmount()
  })

  it('形态切换无残留（纯文本行 → QA 行）: 双框按新行回填', async () => {
    const { wrapper, setup } = await mountView()

    await buttonsWithText(wrapper, '编辑')[1].trigger('click')
    await flushPromises()
    expect(setup.editIsQa).toBe(false)

    await clickButton(wrapper, '取消') // 模拟真实操作: 关闭对话框后再编辑另一行
    expect(modal(wrapper).exists()).toBe(false)
    await buttonsWithText(wrapper, '编辑')[0].trigger('click')
    await flushPromises()

    const tas = modalTextareas(wrapper)
    expect(tas).toHaveLength(2)
    expect((tas[0].element as HTMLTextAreaElement).value).toBe('如何退货？')
    expect((tas[1].element as HTMLTextAreaElement).value).toBe('进入订单详情页申请退货')
    expect(setup.editForm.original_text).toBe(QA_ROW.original_text)
    expect(setup.editForm.id).toBe(QA_ROW.id)

    wrapper.unmount()
  })
})

describe('KnowledgeView 编辑提交互斥（design D4）', () => {
  it('QA 形态提交：updateKnowledge 载荷无 original_text 键, 成功后关闭并刷新', async () => {
    const { wrapper } = await mountView()

    await buttonsWithText(wrapper, '编辑')[0].trigger('click') // QA 行
    await flushPromises()
    await clickButton(wrapper, '保存')

    expect(knowledgeApi.mockUpdate).toHaveBeenCalledTimes(1)
    const payload = knowledgeApi.mockUpdate.mock.calls[0][0] as Record<string, unknown>
    expect('original_text' in payload).toBe(false)
    expect('question' in payload).toBe(true)
    expect('answer' in payload).toBe(true)
    expect(payload).toMatchObject({
      id: QA_ROW.id,
      question: '如何退货？',
      answer: '进入订单详情页申请退货',
      status: 1,
      hotness: 2,
    })
    expect(vi.mocked(message.success)).toHaveBeenCalledWith('编辑成功')
    expect(modal(wrapper).exists()).toBe(false)
    expect(knowledgeApi.mockList).toHaveBeenCalledTimes(2)

    wrapper.unmount()
  })

  it('纯文本形态提交：updateKnowledge 载荷无 question/answer 键', async () => {
    const { wrapper } = await mountView()

    await buttonsWithText(wrapper, '编辑')[1].trigger('click') // 纯文本行
    await flushPromises()
    await clickButton(wrapper, '保存')

    expect(knowledgeApi.mockUpdate).toHaveBeenCalledTimes(1)
    const payload = knowledgeApi.mockUpdate.mock.calls[0][0] as Record<string, unknown>
    expect('question' in payload).toBe(false)
    expect('answer' in payload).toBe(false)
    expect('original_text' in payload).toBe(true)
    expect(payload).toMatchObject({
      id: TEXT_ROW.id,
      original_text: '纯文本知识内容',
      status: 1,
    })

    wrapper.unmount()
  })

  it('QA 编辑清空问题后提交被拦截, 不调 updateKnowledge', async () => {
    const { wrapper, setup } = await mountView()

    await buttonsWithText(wrapper, '编辑')[0].trigger('click') // QA 行
    await flushPromises()
    setup.editForm.question = ''
    await clickButton(wrapper, '保存')

    expect(vi.mocked(message.warning)).toHaveBeenCalledWith('请输入问题')
    expect(knowledgeApi.mockUpdate).not.toHaveBeenCalled()

    wrapper.unmount()
  })
})
