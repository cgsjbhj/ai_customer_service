/**
 * 绑定变更审核页单测（spec: binding-sync「审核应用」）
 *
 * 验证：1. 挂载加载待审列表与待审计数 2. 同意/拒绝走 decideProposal 并刷新 3. 状态筛选切换重拉
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const syncApi = vi.hoisted(() => ({
  mockList: vi.fn(),
  mockDecide: vi.fn(),
  mockStatus: vi.fn(),
}))

vi.mock('@/api/modules/binding-sync', () => ({
  listProposals: syncApi.mockList,
  decideProposal: syncApi.mockDecide,
  getBindingSyncStatus: syncApi.mockStatus,
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn() },
}))

import BindingSyncReviewView from '@/views/binding-sync/BindingSyncReviewView.vue'

const PROPOSALS = {
  items: [
    {
      id: 7,
      roomid: 'R_api',
      old_room_name: 'Z（贝）API群',
      new_room_name: '1Z（高）API群',
      current_binding: '["tangbei"]',
      inferred_binding: '["zhangzhigao"]',
      rule_desc: 'code:高',
      source: 'rename',
      status: 'pending',
      decided_by: null,
    },
  ],
  page: 1,
  page_size: 20,
  total: 1,
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SetupState = any

function mountView() {
  return mount(BindingSyncReviewView, {
    global: {
      stubs: { 'n-text': { template: '<span><slot /></span>' } },
    },
  })
}

describe('BindingSyncReviewView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    syncApi.mockList.mockResolvedValue(PROPOSALS)
    syncApi.mockStatus.mockResolvedValue({ mode: 'review', pending_count: 1, is_default_rules: true })
  })

  it('挂载加载待审列表与计数', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(syncApi.mockList).toHaveBeenCalledWith({ status: 'pending', page: 1, page_size: 20 })
    expect(syncApi.mockStatus).toHaveBeenCalled()
    const setup: SetupState = wrapper.vm.$.setupState
    expect(setup.items).toHaveLength(1)
    expect(setup.pendingCount).toBe(1)
  })

  it('同意走 decideProposal(approve) 并刷新列表与计数', async () => {
    syncApi.mockDecide.mockResolvedValueOnce({ ...PROPOSALS.items[0], status: 'approved' })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    await setup.onDecide(PROPOSALS.items[0], 'approve')
    await flushPromises()

    expect(syncApi.mockDecide).toHaveBeenCalledWith(7, 'approve')
    expect(syncApi.mockList.mock.calls.length).toBeGreaterThanOrEqual(2)
    expect(syncApi.mockStatus.mock.calls.length).toBeGreaterThanOrEqual(2)
  })

  it('拒绝走 decideProposal(reject)', async () => {
    syncApi.mockDecide.mockResolvedValueOnce({ ...PROPOSALS.items[0], status: 'rejected' })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    await setup.onDecide(PROPOSALS.items[0], 'reject')
    await flushPromises()

    expect(syncApi.mockDecide).toHaveBeenCalledWith(7, 'reject')
  })

  it('单击「同意」直接调用 decideProposal(approve)，无确认气泡（spec: binding-review-direct-apply）', async () => {
    syncApi.mockDecide.mockResolvedValueOnce({ ...PROPOSALS.items[0], status: 'approved' })
    const wrapper = mountView()
    await flushPromises()

    const approveBtn = wrapper.findAll('button').find((b) => b.text() === '同意')
    expect(approveBtn).toBeTruthy()
    await approveBtn!.trigger('click')
    await flushPromises()

    // 直接调用：不出现 popconfirm 确认文案
    expect(wrapper.text()).not.toContain('确认？')
    expect(syncApi.mockDecide).toHaveBeenCalledWith(7, 'approve')
  })
})
