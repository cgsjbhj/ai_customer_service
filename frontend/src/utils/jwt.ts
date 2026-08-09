/**
 * JWT 过期时间解析工具。
 * 前端仅需 access_token 的 exp 字段判断是否临近过期, 不做签名校验 (签名由后端把关)。
 */

// base64url → UTF-8 字符串 (兼容 Unicode payload)
function base64UrlDecode(input: string): string {
  const base64 = input.replace(/-/g, '+').replace(/_/g, '/')
  const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=')
  const binary = atob(padded)
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0))
  return new TextDecoder().decode(bytes)
}

/**
 * 解析 JWT 的 exp 字段 (UNIX 秒)。
 * 非 JWT 或解析失败返回 null。
 */
export function decodeJwtExp(token: string): number | null {
  try {
    const parts = token.split('.')
    if (parts.length !== 3) return null
    const payload = JSON.parse(base64UrlDecode(parts[1]))
    return typeof payload.exp === 'number' ? payload.exp : null
  } catch {
    return null
  }
}

/**
 * 判断 access_token 是否已过期 (含提前量 skew, 默认提前 30s 触发刷新)。
 * 无法解析 (非 JWT / 缺 exp) 视为已过期, 走刷新路径。
 */
export function isTokenExpired(token: string, skewMs = 30_000): boolean {
  const exp = decodeJwtExp(token)
  if (exp === null) return true
  return exp * 1000 - skewMs <= Date.now()
}
