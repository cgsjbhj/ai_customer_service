/**
 * RoomBindingsDrawer 统一群绑定编辑抽屉单测
 *
 * 验证（spec: room-binding「绑定页面交互与动效」）：
 * 1. 打开抽屉懒加载绑定明细（getRoomBindings），回填员工/部门多选
 * 2. 保存走全量替换（saveRoomBindings 携带 staff_ids + department_ids）并 emit saved
 * 3. 清空走 clearRoomBindings
 * 4. 当前绑定 chips 带 TransitionGroup 过渡类（binding-chips 容器，动效 200ms 标准）
 *
 * 策略：mock room API 与 naive-ui 离散 message；NDrawer teleport 到 body，DOM 断言走 document.body。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const roomApi = vi.hoisted(() => ({
  mockGet: vi.fn(),
  mockSave: vi.fn(),
  mockClear: vi.fn(),
}))

vi.mock('@/api/modules/room', async (importOriginal) => {
  const original = await importOriginal<typeof import('@/api/modules/room')>()
  return {
    ...original,
    getRoomBindings: roomApi.mockGet,
    saveRoomBindings: roomApi.mockSave,
    clearRoomBindings: roomApi.mockClear,
  }
})

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn() },
}))

import RoomBindingsDrawer from '@/components/common/RoomBindingsDrawer.vue'
import type { RoomBindingsData } from '@/api/modules/room'

const STAFF_LIST = [
  { id: 1, wx_user_id: 'wx_a', name: '张三', department_id: 10, is_active: true },
  { id: 2, wx_user_id: 'wx_b', name: '李四', department_id: 10, is_active: true },
  { id: 3, wx_user_id: 'wx_c', name: '王五', department_id: null, is_active: true },
]

const BINDINGS: RoomBindingsData = {
  roomid: 'r1',
  items: [
    { target_type: 'staff', target_id: 3, target_name: '王五', members: [] },
    {
      target_type: 'department',
      target_id: 10,
      target_name: '客服部',
      members: [
        { staff_id: 1, staff_name: '张三', wx_user_id: 'wx_a' },
        { staff_id: 2, staff_name: '李四', wx_user_id: 'wx_b' },
      ],
    },
  ],
}

function mountDrawer() {
  return mount(RoomBindingsDrawer, {
    props: {
      show: true,
      roomid: 'r1',
      roomName: '绑定测试群',
      staffList: STAFF_LIST,
      departmentOptions: [
        { label: '客服部', value: 10 },
        { label: '售后部', value: 20 },
      ],
    },
    global: {
      // NDrawer/NSkeleton 等按需组件在 vitest 无全局注册，走组件自身 import，无需额外提供
    },
  })
}

// <script setup> 绑定经 setupState 访问
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SetupState = any

describe('RoomBindingsDrawer', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('打开时懒加载绑定明细并回填多选', async () => {
    roomApi.mockGet.mockResolvedValueOnce(BINDINGS)
    const wrapper = mountDrawer()
    await flushPromises()

    expect(roomApi.mockGet).toHaveBeenCalledWith('r1')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const setup = (wrapper.vm as any).$.setupState ?? {}
    expect(setup.items as unknown[]).toHaveLength(2)
    expect(setup.selectedStaffIds).toEqual([3])
    expect(setup.selectedDepartmentIds).toEqual([10])
    // 部门成员预览从员工列表推导（部门 10 → 张三、李四）
    expect(setup.previewMemberNames[10]).toBe('张三、李四')
  })

  it('保存走全量替换并 emit saved', async () => {
    roomApi.mockGet.mockResolvedValue(BINDINGS)
    roomApi.mockSave.mockResolvedValueOnce({ id: 1 })
    const wrapper = mountDrawer()
    await flushPromises()

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const setup = (wrapper.vm as any).$.setupState
    setup.selectedStaffIds = [1, 3]
    setup.selectedDepartmentIds = [20]
    await setup.onSave()
    await flushPromises()

    expect(roomApi.mockSave).toHaveBeenCalledWith({
      roomid: 'r1',
      staff_ids: [1, 3],
      department_ids: [20],
    })
    expect(wrapper.emitted('saved')).toBeTruthy()
  })

  it('清空走 clearRoomBindings 并 emit saved', async () => {
    roomApi.mockGet.mockResolvedValue(BINDINGS)
    roomApi.mockClear.mockResolvedValueOnce({ id: 1 })
    const wrapper = mountDrawer()
    await flushPromises()

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const setup = (wrapper.vm as any).$.setupState
    await setup.onClear()
    await flushPromises()

    expect(roomApi.mockClear).toHaveBeenCalledWith('r1')
    expect(wrapper.emitted('saved')).toBeTruthy()
  })

  it('当前绑定以 TransitionGroup chips 呈现（动效容器类存在）', async () => {
    roomApi.mockGet.mockResolvedValue(BINDINGS)
    mountDrawer()
    await flushPromises()
    await new Promise((resolve) => setTimeout(resolve, 0))

    const chipsContainer = document.body.querySelector('.binding-chips')
    expect(chipsContainer).toBeTruthy()
    // chips 内容渲染（员工名 + 部门名）
    expect(chipsContainer?.textContent).toContain('王五')
    expect(chipsContainer?.textContent).toContain('部门·客服部')
  })
})
