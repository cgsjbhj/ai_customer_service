/**
 * staff API 模块单元测试
 *
 * 测试策略: vi.mock 替换 @/api/request，验证 POST 路径与参数
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const mockPost = vi.fn()

vi.mock('@/api/request', () => ({
  default: {
    post: mockPost,
  },
}))

describe('staff API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('listStaff', () => {
    it('should call POST /staff/list with correct params', async () => {
      const mockResponse = {
        items: [
          {
            id: 1,
            wx_user_id: 'wx_001',
            name: '李四',
            department_id: 1,
            department_name: '交付组',
            is_active: true,
            employee_no: null,
            joined_at: null,
            remark: null,
            created_at: '2026-07-31 00:00:00',
          },
        ],
        page: 1,
        page_size: 20,
        total: 1,
      }
      mockPost.mockResolvedValueOnce(mockResponse)

      const { listStaff } = await import('@/api/modules/staff')
      const result = await listStaff({ page: 1, page_size: 20, department_id: 1 })

      expect(mockPost).toHaveBeenCalledWith('/staff/list', {
        page: 1,
        page_size: 20,
        department_id: 1,
      })
      expect(result.items[0].department_name).toBe('交付组')
      expect(result.total).toBe(1)
    })

    it('should omit optional params when not provided', async () => {
      mockPost.mockResolvedValueOnce({ items: [], page: 1, page_size: 10, total: 0 })

      const { listStaff } = await import('@/api/modules/staff')
      await listStaff({ page: 1, page_size: 10 })

      expect(mockPost).toHaveBeenCalledWith('/staff/list', { page: 1, page_size: 10 })
    })
  })

  describe('createStaff', () => {
    it('should call POST /staff/create with correct params', async () => {
      const mockCreated = {
        id: 2,
        wx_user_id: 'wx_002',
        name: '王五',
        department_id: null,
        department_name: null,
        is_active: true,
        employee_no: null,
        joined_at: null,
        remark: null,
        created_at: '2026-07-31 00:00:00',
      }
      mockPost.mockResolvedValueOnce(mockCreated)

      const { createStaff } = await import('@/api/modules/staff')
      const result = await createStaff({ wx_user_id: 'wx_002', name: '王五' })

      expect(mockPost).toHaveBeenCalledWith('/staff/create', { wx_user_id: 'wx_002', name: '王五' })
      expect(result).toEqual(mockCreated)
    })
  })

  describe('updateStaff', () => {
    it('should call POST /staff/update with id and fields', async () => {
      mockPost.mockResolvedValueOnce({
        id: 1,
        wx_user_id: 'wx_001',
        name: '新名字',
        department_id: 2,
        department_name: null,
        is_active: false,
        employee_no: null,
        joined_at: null,
        remark: null,
        created_at: '',
      })

      const { updateStaff } = await import('@/api/modules/staff')
      await updateStaff({ id: 1, name: '新名字', department_id: 2, is_active: false })

      expect(mockPost).toHaveBeenCalledWith('/staff/update', {
        id: 1,
        name: '新名字',
        department_id: 2,
        is_active: false,
      })
    })
  })

  describe('deleteStaff', () => {
    it('should call POST /staff/delete with { id }', async () => {
      mockPost.mockResolvedValueOnce(undefined)

      const { deleteStaff } = await import('@/api/modules/staff')
      await deleteStaff(5)

      expect(mockPost).toHaveBeenCalledWith('/staff/delete', { id: 5 })
    })

    it('should reject when not found', async () => {
      const notFound = new Error('员工不存在')
      ;(notFound as any).code = 1004
      ;(notFound as any).name = 'BizError'
      mockPost.mockRejectedValueOnce(notFound)

      const { deleteStaff } = await import('@/api/modules/staff')
      await expect(deleteStaff(99999)).rejects.toThrow('员工不存在')
    })
  })
})
