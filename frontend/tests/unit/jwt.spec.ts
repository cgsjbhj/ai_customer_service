/**
 * JWT 过期时间工具单元测试
 */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { decodeJwtExp, isTokenExpired } from '@/utils/jwt'

function makeJwt(exp?: number): string {
  const b64url = (obj: unknown): string =>
    btoa(JSON.stringify(obj)).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_')
  const header = b64url({ alg: 'HS256', typ: 'JWT' })
  const payload = b64url(exp === undefined ? { sub: '1' } : { sub: '1', type: 'access', exp })
  return `${header}.${payload}.signature`
}

describe('decodeJwtExp', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('解析合法 JWT 的 exp (UNIX 秒)', () => {
    expect(decodeJwtExp(makeJwt(1_700_000_000))).toBe(1_700_000_000)
  })

  it('非 JWT (无三段) 返回 null', () => {
    expect(decodeJwtExp('not-a-jwt')).toBeNull()
    expect(decodeJwtExp('a.b')).toBeNull()
  })

  it('payload 缺 exp 或非法时返回 null', () => {
    expect(decodeJwtExp(makeJwt())).toBeNull()
    expect(decodeJwtExp('h.!!!.s')).toBeNull()
  })

  it('isTokenExpired: 已过期 token 返回 true', () => {
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    const past = Math.floor(Date.now() / 1000) - 60
    expect(isTokenExpired(makeJwt(past))).toBe(true)
  })

  it('isTokenExpired: 未过期 token 返回 false', () => {
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    const future = Math.floor(Date.now() / 1000) + 3600
    expect(isTokenExpired(makeJwt(future))).toBe(false)
  })

  it('isTokenExpired: 临近过期但未到提前量则不视为过期', () => {
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    const now = Math.floor(Date.now() / 1000)
    // 提前 10s (小于默认 30s skew) → 视为已过期
    expect(isTokenExpired(makeJwt(now + 10))).toBe(true)
    // 提前 60s (大于默认 30s skew) → 未过期
    expect(isTokenExpired(makeJwt(now + 60))).toBe(false)
  })

  it('isTokenExpired: 无法解析的 token 视为已过期 (触发刷新路径)', () => {
    expect(isTokenExpired('opaque-token')).toBe(true)
  })
})
