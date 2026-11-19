/**
 * 超时规则 API 模块单元测试（spec: reply-timeout-rules「规则范围绑定存储契约」）
 *
 * 测试策略: vi.mock 替换 @/api/request, 验证 normalizeTimeoutRule 读入归一
 * 1. 旧单值 room_keyword 并入 room_keywords（去重）
 * 2. 编辑态剔除 room_keyword（防清空关键词保存后旧值复活）
 * 3. 集合字段独立拷贝（编辑不串引用）+ 缺省归一（type=normal / 空集合）
 */
import { describe, it, expect, vi } from 'vitest'

const { mockPost } = vi.hoisted(() => ({ mockPost: vi.fn() }))

vi.mock('@/api/request', () => ({
  default: {
    post: mockPost,
  },
}))

import { normalizeTimeoutRule } from '@/api/modules/reply-timeout'

describe('normalizeTimeoutRule（范围绑定读入归一）', () => {
  it('旧单值 room_keyword 并入多选（去重保序）', () => {
    const rule = normalizeTimeoutRule({
      name: '旧档',
      staff_wx_ids: ['a'],
      threshold_seconds: 300,
      room_keyword: '央厨',
    })

    expect(rule.room_keywords).toEqual(['央厨'])
    expect(rule.room_keyword).toBeUndefined()
    expect(rule.type).toBe('normal')
  })

  it('已有 room_keywords 且与旧值并存时合并去重', () => {
    const rule = normalizeTimeoutRule({
      name: '并存',
      staff_wx_ids: ['a'],
      threshold_seconds: 300,
      room_keywords: ['生鲜', '央厨'],
      room_keyword: '央厨',
    })

    expect(rule.room_keywords).toEqual(['生鲜', '央厨'])
  })

  it('无任何关键词时归一为空数组（=全部群）', () => {
    const rule = normalizeTimeoutRule({ name: '全群', staff_wx_ids: ['a'], threshold_seconds: 300 })

    expect(rule.room_keywords).toEqual([])
    expect(rule.owner_wx_ids).toEqual([])
  })

  it('集合字段独立拷贝, 编辑原对象不串引用', () => {
    const raw = {
      name: '拷贝',
      staff_wx_ids: ['a'],
      threshold_seconds: 300,
      room_keywords: ['央厨'],
      owner_wx_ids: ['zhang'],
      notify_wx_ids: ['kefu'],
      schedule: { weekdays: [1], start: '09:00', end: '18:00' },
    }
    const rule = normalizeTimeoutRule(raw)

    rule.staff_wx_ids!.push('b')
    rule.room_keywords!.push('生鲜')
    rule.owner_wx_ids!.push('li')
    rule.notify_wx_ids!.push('kefu2')
    rule.schedule!.weekdays!.push(2)

    expect(raw.staff_wx_ids).toEqual(['a'])
    expect(raw.room_keywords).toEqual(['央厨'])
    expect(raw.owner_wx_ids).toEqual(['zhang'])
    expect(raw.notify_wx_ids).toEqual(['kefu'])
    expect(raw.schedule?.weekdays).toEqual([1])
  })
})
