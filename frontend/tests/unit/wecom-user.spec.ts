/**
 * wecom-user API 模块单元测试
 *
 * 测试策略:
 * - 使用 vi.mock 替换 @/api/request 模块, 不发起真实 HTTP 请求
 * - 验证三个函数调用正确的 POST 路径与参数
 * - 验证自动解包 data (mock 已模拟拦截器行为)
 * - 验证非零 code 抛错
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'

const mockPost = vi.fn()

vi.mock('@/api/request', () => ({
  default: {
    post: mockPost,
  },
}))

describe('wecom-user API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('listWecomUsers', () => {
    it('should call POST /wecom-user/list with correct params', async () => {
      const mockResponse = {
        items: [
          {
            id: 1,
            wx_user_id: 'user001',
            user_type: 2,
            group_name: '测试群',
            name: '张三',
            group_id: 0,
            join_time: 1700000000000,
            created_at: '2026-01-01 00:00:00',
            updated_at: '2026-01-01 00:00:00',
          },
        ],
        total: 1,
        page: 1,
        page_size: 20,
      }
      mockPost.mockResolvedValueOnce(mockResponse)

      const { listWecomUsers } = await import('@/api/modules/wecom-user')
      const result = await listWecomUsers({ page: 1, page_size: 20, user_type: 2 })

      expect(mockPost).toHaveBeenCalledWith('/wecom-user/list', {
        page: 1,
        page_size: 20,
        user_type: 2,
      })
      expect(result.items).toEqual(mockResponse.items)
      expect(result.total).toBe(1)
      expect(result.page).toBe(1)
      expect(result.page_size).toBe(20)
    })

    it('should call POST /wecom-user/list with optional search params omitted', async () => {
      mockPost.mockResolvedValueOnce({ items: [], total: 0, page: 1, page_size: 10 })

      const { listWecomUsers } = await import('@/api/modules/wecom-user')
      await listWecomUsers({ page: 1, page_size: 10 })

      expect(mockPost).toHaveBeenCalledWith('/wecom-user/list', { page: 1, page_size: 10 })
    })

    it('should reject when non-zero code returned', async () => {
      const bizError = new Error('请求失败')
      ;(bizError as any).code = 2001
      ;(bizError as any).name = 'BizError'
      mockPost.mockRejectedValueOnce(bizError)

      const { listWecomUsers } = await import('@/api/modules/wecom-user')
      await expect(listWecomUsers({ page: 1, page_size: 20 })).rejects.toThrow('请求失败')
    })

    it('should reject when network error occurs', async () => {
      mockPost.mockRejectedValueOnce(new Error('Network Error'))

      const { listWecomUsers } = await import('@/api/modules/wecom-user')
      await expect(listWecomUsers({ page: 1, page_size: 20 })).rejects.toThrow('Network Error')
    })
  })

  describe('updateWecomUser', () => {
    it('should call POST /wecom-user/update with correct params', async () => {
      const mockUpdated = {
        id: 1,
        wx_user_id: 'user001',
        user_type: 3,
        group_name: '测试群',
        name: '张三',
        group_id: 100,
        join_time: 1700000000000,
        created_at: '2026-01-01 00:00:00',
        updated_at: '2026-01-02 00:00:00',
      }
      mockPost.mockResolvedValueOnce(mockUpdated)

      const { updateWecomUser } = await import('@/api/modules/wecom-user')
      const result = await updateWecomUser({ id: 1, user_type: 3, group_id: 100 })

      expect(mockPost).toHaveBeenCalledWith('/wecom-user/update', {
        id: 1,
        user_type: 3,
        group_id: 100,
      })
      expect(result).toEqual(mockUpdated)
    })

    it('should reject when updating non-existent user', async () => {
      const notFoundError = new Error('用户不存在')
      ;(notFoundError as any).code = 1004
      ;(notFoundError as any).name = 'BizError'
      mockPost.mockRejectedValueOnce(notFoundError)

      const { updateWecomUser } = await import('@/api/modules/wecom-user')
      await expect(updateWecomUser({ id: 99999, user_type: 2 })).rejects.toThrow('用户不存在')
    })
  })

  describe('deleteWecomUser', () => {
    it('should call POST /wecom-user/delete with correct params', async () => {
      mockPost.mockResolvedValueOnce(undefined)

      const { deleteWecomUser } = await import('@/api/modules/wecom-user')
      await deleteWecomUser({ id: 1 })

      expect(mockPost).toHaveBeenCalledWith('/wecom-user/delete', { id: 1 })
    })

    it('should reject when deleting non-existent user', async () => {
      const notFoundError = new Error('用户不存在')
      ;(notFoundError as any).code = 1004
      ;(notFoundError as any).name = 'BizError'
      mockPost.mockRejectedValueOnce(notFoundError)

      const { deleteWecomUser } = await import('@/api/modules/wecom-user')
      await expect(deleteWecomUser({ id: 99999 })).rejects.toThrow('用户不存在')
    })
  })
})
