import { beforeEach, describe, expect, it, vi } from 'vitest'

const mockPost = vi.fn()

vi.mock('@/api/request', () => ({
  default: { post: mockPost },
}))

describe('binding group API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('save posts to /binding-groups/save', async () => {
    mockPost.mockResolvedValueOnce({ id: 1 })
    const { saveBindingGroup } = await import('@/api/modules/binding-group')
    await saveBindingGroup({
      id: null, name: 'g', time_slot: 'all', mode: 'auto', is_active: true, staff_ids: [1], roomids: ['r'],
    })
    expect(mockPost).toHaveBeenCalledWith('/binding-groups/save', {
      id: null, name: 'g', time_slot: 'all', mode: 'auto', is_active: true, staff_ids: [1], roomids: ['r'],
    })
  })

  it('list posts to /binding-groups/list', async () => {
    mockPost.mockResolvedValueOnce({ items: [], page: 1, page_size: 20, total: 0 })
    const { listBindingGroups } = await import('@/api/modules/binding-group')
    await listBindingGroups({ page: 1, page_size: 20 })
    expect(mockPost).toHaveBeenCalledWith('/binding-groups/list', { page: 1, page_size: 20 })
  })

  it('get and delete post correct payloads', async () => {
    mockPost.mockResolvedValue({ id: 7 })
    const { getBindingGroup, deleteBindingGroup } = await import('@/api/modules/binding-group')
    await getBindingGroup(7)
    await deleteBindingGroup(7)
    expect(mockPost).toHaveBeenNthCalledWith(1, '/binding-groups/get', { id: 7 })
    expect(mockPost).toHaveBeenNthCalledWith(2, '/binding-groups/delete', { id: 7 })
  })
})
