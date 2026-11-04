import { describe, expect, it } from 'vitest'
import { formatDuration } from '@/views/chat-analysis/format'

// 分钟粒度口径（spec: chat-reply-timeout-metric「用户可见时长展示分钟粒度」）：
// 未回复 / <1分钟 / X分钟（向上取整）/ X时Y分（先取整到总分钟再换算），全程不出现秒。
describe('formatDuration', () => {
  it('null 与 undefined 显示未回复', () => {
    expect(formatDuration(null)).toBe('未回复')
    expect(formatDuration(undefined)).toBe('未回复')
  })

  it('不足 1 分钟显示「<1分钟」', () => {
    expect(formatDuration(0)).toBe('<1分钟')
    expect(formatDuration(45)).toBe('<1分钟')
    expect(formatDuration(59)).toBe('<1分钟')
  })

  it('满 1 分钟向上取整为「X分钟」', () => {
    expect(formatDuration(60)).toBe('1分钟')
    expect(formatDuration(975)).toBe('17分钟') // 16分15秒 → 17
    expect(formatDuration(3540)).toBe('59分钟')
  })

  it('取整后满 1 小时显示「X时Y分」', () => {
    expect(formatDuration(3599)).toBe('1时0分') // 59分59秒 → 60分
    expect(formatDuration(3700)).toBe('1时2分') // → 62分
    expect(formatDuration(7300)).toBe('2时2分')
  })

  it('浮点秒先四舍五入再换算', () => {
    expect(formatDuration(24.3)).toBe('<1分钟')
    expect(formatDuration(59.6)).toBe('1分钟')
  })
})
