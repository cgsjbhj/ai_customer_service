/**
 * knowledge API 模块单元测试（change: knowledge-qa-manage, 任务 7.1a）
 *
 * 验证（design D2/D4/D6）：
 * 1. createKnowledge：POST /knowledge/create + 请求体字段 + 返回透传；
 *    business_module 缺省/undefined 时 JSON 序列化后该键不出现
 * 2. updateKnowledge 双形态载荷透传：QA 形态 {id,question,answer,...} 与
 *    纯文本形态 {id,original_text,...}。KnowledgeUpdate 的三个文本字段均为可选,
 *    类型层不强制互斥, 互斥由组件按编辑形态构造载荷保证（design D4,
 *    运行时互斥证据见 KnowledgeView.spec.ts 提交互斥用例）, 此处断言透传与字段集
 *
 * 测试策略沿用 wecom-user.spec.ts：vi.mock 替换 @/api/request，不发起真实 HTTP。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const mockPost = vi.fn()

vi.mock('@/api/request', () => ({
  default: {
    post: mockPost,
  },
}))

const NEW_ITEM = {
  id: 101,
  file_name: '手工录入',
  line_number: 0,
  uploader: 'tester',
  upload_time: 1760000000000,
  last_modified_time: 1760000000000,
  upload_source: 2,
  file_type: 'qa',
  knowledge_base_id: 'default',
  content_md5: 'abc123',
  business_module: 'billing',
  status: 1,
  original_text: '如何开发票\n进入订单详情页点击开票',
  answer: '进入订单详情页点击开票',
  question: '如何开发票',
  content_size: 15,
  recall_count: 0,
  hotness: 0,
  created_at: '2026-11-25 10:00:00',
  updated_at: '2026-11-25 10:00:00',
}

describe('knowledge API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('createKnowledge', () => {
    it('POST /knowledge/create 携带必填字段并透传返回条目', async () => {
      mockPost.mockResolvedValueOnce(NEW_ITEM)

      const { createKnowledge } = await import('@/api/modules/knowledge')
      const result = await createKnowledge({
        question: '如何开发票',
        answer: '进入订单详情页点击开票',
        knowledge_base_id: 'default',
        business_module: 'billing',
      })

      expect(mockPost).toHaveBeenCalledWith('/knowledge/create', {
        question: '如何开发票',
        answer: '进入订单详情页点击开票',
        knowledge_base_id: 'default',
        business_module: 'billing',
      })
      expect(result).toEqual(NEW_ITEM)
    })

    it('business_module 缺省时请求体不含该键', async () => {
      mockPost.mockResolvedValueOnce(NEW_ITEM)

      const { createKnowledge } = await import('@/api/modules/knowledge')
      await createKnowledge({
        question: 'Q',
        answer: 'A',
        knowledge_base_id: 'default',
      })

      const payload = mockPost.mock.calls[0][1] as Record<string, unknown>
      expect('business_module' in payload).toBe(false)
    })

    it('business_module 显式传 undefined 时键存在但 JSON 序列化后剔除', async () => {
      // 视图层以 `business_module: createForm.business_module || undefined` 传参,
      // 该形态到达 API 层为「键存在、值 undefined」; axios JSON 序列化会剔除 undefined 键
      mockPost.mockResolvedValueOnce(NEW_ITEM)

      const { createKnowledge } = await import('@/api/modules/knowledge')
      await createKnowledge({
        question: 'Q',
        answer: 'A',
        knowledge_base_id: 'default',
        business_module: undefined,
      })

      const payload = mockPost.mock.calls[0][1] as Record<string, unknown>
      expect('business_module' in payload).toBe(true)
      expect(payload.business_module).toBeUndefined()
      expect('business_module' in JSON.parse(JSON.stringify(payload))).toBe(false)
    })
  })

  describe('updateKnowledge 双形态载荷', () => {
    it('QA 形态 {id,question,answer,...} POST /knowledge/update 透传', async () => {
      mockPost.mockResolvedValueOnce(NEW_ITEM)

      const { updateKnowledge } = await import('@/api/modules/knowledge')
      const payload = {
        id: 101,
        question: '如何开发票（改）',
        answer: '进入订单详情页点击开票（改）',
        status: 1,
        business_module: 'billing',
        hotness: 3,
      }
      const result = await updateKnowledge(payload)

      expect(mockPost).toHaveBeenCalledWith('/knowledge/update', payload)
      expect(result).toEqual(NEW_ITEM)
    })

    it('纯文本形态 {id,original_text,...} POST /knowledge/update 透传', async () => {
      mockPost.mockResolvedValueOnce(NEW_ITEM)

      const { updateKnowledge } = await import('@/api/modules/knowledge')
      const payload = {
        id: 102,
        original_text: '纯文本内容（改）',
        status: 0,
        hotness: 0,
      }
      const result = await updateKnowledge(payload)

      expect(mockPost).toHaveBeenCalledWith('/knowledge/update', payload)
      expect(result).toEqual(NEW_ITEM)
    })

    it('两种形态字段集互斥：QA 载荷无 original_text 键, 纯文本载荷无 question/answer 键', async () => {
      mockPost.mockResolvedValue(NEW_ITEM)

      const { updateKnowledge } = await import('@/api/modules/knowledge')
      await updateKnowledge({ id: 1, question: 'Q', answer: 'A' })
      await updateKnowledge({ id: 2, original_text: 'T' })

      const qaPayload = mockPost.mock.calls[0][1] as Record<string, unknown>
      const textPayload = mockPost.mock.calls[1][1] as Record<string, unknown>
      expect('original_text' in qaPayload).toBe(false)
      expect('question' in textPayload).toBe(false)
      expect('answer' in textPayload).toBe(false)
    })
  })
})
