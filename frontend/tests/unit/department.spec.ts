/**
 * department API 模块单元测试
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

describe('department API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('listDepartments', () => {
    it('should call POST /departments/list with correct params', async () => {
      const mockResponse = {
        items: [
          {
            id: 1,
            name: '交付组',
            code: 'DELIVERY',
            sort_order: 1,
            is_active: true,
            created_at: '2026-07-31 00:00:00',
          },
        ],
        page: 1,
        page_size: 20,
        total: 1,
      }
      mockPost.mockResolvedValueOnce(mockResponse)

      const { listDepartments } = await import('@/api/modules/department')
      const result = await listDepartments({ page: 1, page_size: 20, keyword: '交付' })

      expect(mockPost).toHaveBeenCalledWith('/departments/list', {
        page: 1,
        page_size: 20,
        keyword: '交付',
      })
      expect(result.items).toEqual(mockResponse.items)
      expect(result.total).toBe(1)
    })
  })

  describe('createDepartment', () => {
    it('should call POST /departments/create with correct params', async () => {
      const mockCreated = {
        id: 2,
        name: '售后组',
        code: null,
        sort_order: 0,
        is_active: true,
        created_at: '2026-07-31 00:00:00',
      }
      mockPost.mockResolvedValueOnce(mockCreated)

      const { createDepartment } = await import('@/api/modules/department')
      const result = await createDepartment({ name: '售后组' })

      expect(mockPost).toHaveBeenCalledWith('/departments/create', { name: '售后组' })
      expect(result).toEqual(mockCreated)
    })
  })

  describe('updateDepartment', () => {
    it('should call POST /departments/update with id and fields', async () => {
      mockPost.mockResolvedValueOnce({ id: 1, name: '新名称', code: null, sort_order: 0, is_active: true, created_at: '' })

      const { updateDepartment } = await import('@/api/modules/department')
      await updateDepartment({ id: 1, name: '新名称', is_active: false })

      expect(mockPost).toHaveBeenCalledWith('/departments/update', {
        id: 1,
        name: '新名称',
        is_active: false,
      })
    })
  })

  describe('deleteDepartment', () => {
    it('should call POST /departments/delete with { id }', async () => {
      mockPost.mockResolvedValueOnce(undefined)

      const { deleteDepartment } = await import('@/api/modules/department')
      await deleteDepartment(3)

      expect(mockPost).toHaveBeenCalledWith('/departments/delete', { id: 3 })
    })

    it('should reject when BizError', async () => {
      const bizError = new Error('部门下仍有员工绑定，无法删除')
      ;(bizError as any).code = 1001
      ;(bizError as any).name = 'BizError'
      mockPost.mockRejectedValueOnce(bizError)

      const { deleteDepartment } = await import('@/api/modules/department')
      await expect(deleteDepartment(3)).rejects.toThrow('部门下仍有员工绑定，无法删除')
    })
  })
})
