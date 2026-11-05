/**
 * ImplementationGroupView 实施组管理页单测
 *
 * 验证（spec: implementation-group「实施组管理页」）：
 * 1. 列表加载渲染组与成员标签
 * 2. 新增：弹窗录入组名保存 → createImplementationGroup（staff_ids 空数组）
 * 3. 编辑：回填组名与成员 → 保存走全量替换（staff_ids = 当前成员 ID 列表）
 * 4. 删除：确认后调用 deleteImplementationGroup(id)
 *
 * 策略：mock 实施组/员工 API 与 naive-ui 离散 message；DataTable/Modal 用轻量桩（渲染列与行 render 输出）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { defineComponent, h, type VNodeChild } from 'vue'

const igApi = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  del: vi.fn(),
}))
const staffApi = vi.hoisted(() => ({ listStaff: vi.fn() }))

vi.mock('@/api/modules/implementation-group', () => ({
  listImplementationGroups: igApi.list,
  createImplementationGroup: igApi.create,
  updateImplementationGroup: igApi.update,
  deleteImplementationGroup: igApi.del,
}))

vi.mock('@/api/modules/staff', () => ({
  listStaff: staffApi.listStaff,
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}))

import ImplementationGroupView from '@/views/implementation-groups/ImplementationGroupView.vue'

const SlotStub = { template: '<div><slot /></div>' }
// DataTable 桩：渲染每列 title + 每行 render 输出（列 render 产生的 NButton/NTag 为真实组件）
const DataTableStub = defineComponent({
  props: { columns: { type: Array, required: true }, data: { type: Array, required: true } },
  setup(props: { columns: Array<{ title?: string; render?: (row: Record<string, unknown>) => VNodeChild }>; data: Array<Record<string, unknown>> }) {
    return () =>
      h('table', { class: 'data-table-stub' }, [
        h('thead', [h('tr', props.columns.map((c, i) => h('th', { key: i }, String(c.title ?? ''))))]),
        h(
          'tbody',
          props.data.map((row, ri) =>
            h('tr', { key: ri }, props.columns.map((c, ci) => h('td', { key: ci }, [c.render ? c.render(row) : String(row[c.key ?? ''] ?? '')]))),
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
// Popconfirm 桩：点击触发器直接执行 onPositiveClick（跳过确认浮层交互）
const PopconfirmStub = defineComponent({
  setup(_: Record<string, unknown>, ctx: { slots: { trigger?: () => unknown }; attrs: Record<string, unknown> }) {
    return () =>
      h(
        'span',
        { class: 'popconfirm-stub', onClick: ctx.attrs['onPositiveClick'] as ((e: Event) => void) | undefined },
        [ctx.slots.trigger?.()],
      )
  },
})
// Form 桩：暴露 validate（视图保存前调用）
const FormStub = {
  name: 'Form',
  template: '<form class="form-stub"><slot /></form>',
  methods: { validate: () => Promise.resolve(true) },
}

const GROUP = {
  id: 1,
  name: '实施一组',
  is_active: true,
  created_at: '2026-11-04 10:00:00',
  members: [
    { staff_id: 9, staff_name: '孟然', wx_user_id: 'wx_member' },
    { staff_id: 10, staff_name: '张三', wx_user_id: 'wx_zs' },
  ],
}

function mountView() {
  return mount(ImplementationGroupView, {
    global: {
      stubs: {
        Card: SlotStub,
        DataTable: DataTableStub,
        Form: FormStub,
        FormItem: { props: ['label'], template: '<div class="form-item-stub">{{ label }}<slot /></div>' },
        Modal: ModalStub,
        Popconfirm: PopconfirmStub,
      },
    },
  })
}

async function clickButton(wrapper: ReturnType<typeof mount>, text: string): Promise<void> {
  const btn = wrapper.findAll('button').find((b) => b.text().includes(text))
  expect(btn, `button containing "${text}"`).toBeTruthy()
  await btn!.trigger('click')
  await flushPromises()
}

describe('ImplementationGroupView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    igApi.list.mockResolvedValue({ items: [GROUP], page: 1, page_size: 20, total: 1 })
    igApi.create.mockResolvedValue({ ...GROUP, id: 2, members: [] })
    igApi.update.mockResolvedValue(GROUP)
    igApi.del.mockResolvedValue(GROUP)
    staffApi.listStaff.mockResolvedValue({
      items: [
        { id: 9, wx_user_id: 'wx_member', name: '孟然', department_id: 10, department_name: '交付部', is_active: true },
        { id: 10, wx_user_id: 'wx_zs', name: '张三', department_id: 20, department_name: '销售部', is_active: true },
      ],
      page: 1,
      page_size: 100,
      total: 2,
    })
  })

  it('loads and renders groups with member tags', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(igApi.list).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 20 }))
    // 在职员工候选（跨部门）分页拉取
    expect(staffApi.listStaff).toHaveBeenCalledWith(expect.objectContaining({ is_active: true, page: 1, page_size: 100 }))
    expect(wrapper.text()).toContain('实施一组')
    expect(wrapper.text()).toContain('孟然')
    expect(wrapper.text()).toContain('张三')
    expect(wrapper.find('.modal-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('creates a group via dialog (empty members)', async () => {
    const wrapper = mountView()
    await flushPromises()

    await clickButton(wrapper, '新增实施组')
    expect(wrapper.find('.modal-stub').exists()).toBe(true)
    const nameInput = wrapper.find('.modal-stub input')
    await nameInput.setValue('实施二组')
    await clickButton(wrapper, '保存')

    expect(igApi.create).toHaveBeenCalledWith({ name: '实施二组', is_active: true, staff_ids: [] })
    expect(igApi.list).toHaveBeenCalledTimes(2) // 首载 + 保存后刷新
    wrapper.unmount()
  })

  it('edits a group submitting full member replacement', async () => {
    const wrapper = mountView()
    await flushPromises()

    await clickButton(wrapper, '编辑')
    const modal = wrapper.find('.modal-stub')
    expect(modal.exists()).toBe(true)
    // 回填组名与成员（全量替换 payload = 当前成员 ID 列表）
    expect((modal.find('input').element as HTMLInputElement).value).toBe('实施一组')
    await clickButton(wrapper, '保存')

    expect(igApi.update).toHaveBeenCalledWith({
      id: 1,
      name: '实施一组',
      is_active: true,
      staff_ids: [9, 10],
    })
    wrapper.unmount()
  })

  it('deletes a group after confirm', async () => {
    const wrapper = mountView()
    await flushPromises()

    await clickButton(wrapper, '删除')

    expect(igApi.del).toHaveBeenCalledWith(1)
    expect(igApi.list).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })
})
