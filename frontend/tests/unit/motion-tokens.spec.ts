/**
 * 动效 token 层单测（spec: frontend-motion「动效 token 层（两档体系）」）
 *
 * 验证：
 * 1. 两档时长/缓动/交错 token 变量定义齐全（微交互 150/200/250ms、舞台 320ms + expo-out、stagger 45ms）
 * 2. 共享过渡类齐全（motion-fade / motion-fade-up / motion-list / motion-reveal / motion-stagger / page-fade / skeleton-shimmer）
 * 3. main.ts 全局接入 motion.css
 *
 * 策略：vitest 默认不加载真实 CSS，直接读源文件文本断言（防误删防漂移的最稳姿态）。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const cssPath = resolve(__dirname, '../../src/styles/motion.css')
const css = readFileSync(cssPath, 'utf-8')
const mainTs = readFileSync(resolve(__dirname, '../../src/main.ts'), 'utf-8')

describe('motion token 层', () => {
  it('微交互档 token：150/200/250ms + 标准缓动', () => {
    expect(css).toContain('--motion-duration-fast: 150ms')
    expect(css).toContain('--motion-duration-base: 200ms')
    expect(css).toContain('--motion-duration-slow: 250ms')
    expect(css).toContain('--motion-ease:')
  })

  it('舞台档 token：320ms + expo-out 长缓动 + 交错步长', () => {
    expect(css).toContain('--motion-duration-stage: 320ms')
    expect(css).toContain('--motion-ease-stage: cubic-bezier(0.16, 1, 0.3, 1)')
    expect(css).toContain('--motion-stagger: 45ms')
  })

  it('共享过渡类齐全', () => {
    for (const cls of [
      '.motion-fade-enter-active',
      '.motion-fade-up-enter-active',
      '.motion-list-enter-active',
      '.motion-list-move',
      '.motion-reveal-enter-active',
      '.motion-stagger > *',
      '.page-fade-enter-active',
      '.page-fade-leave-active',
      '.skeleton-shimmer',
    ]) {
      expect(css).toContain(cls)
    }
  })

  it('无缝交叉：离场短淡出（fast 档）先行、入场舞台档 expo 上滑', () => {
    expect(css).toMatch(/\.page-fade-leave-active[\s\S]*?--motion-duration-fast/)
    expect(css).toMatch(/\.page-fade-enter-active[\s\S]*?--motion-duration-stage[\s\S]*?--motion-ease-stage/)
  })

  it('main.ts 全局接入 motion.css', () => {
    expect(mainTs).toContain("@/styles/motion.css")
  })
})
