/**
 * JWT 双 token 刷新机制 E2E (Playwright headless)
 *
 * 测试目标: 真实浏览器 + 真实后端 (localhost:8000) 下验证 access(30min)/refresh(7d) 双 token 全流程。
 * 前置: 后端 WEB 服务运行在 :8000 (playwright.config 仅起前端 5173, 后端需手动启动)。
 *
 * 账号: 复用 seed.py 初始化的 dev 账号 admin/gm_123456 (与既有 auth.spec 同源, 不污染共享库)。
 *
 * 关键技巧 (避免等 access 30min 过期):
 * - 把 localStorage `token` 互换为 refresh_token 值 → 后端 get_current_user 解出 type≠access 立即 401
 *   → 响应拦截器用真正的 refresh_token 调 /refresh → 轮换签发新 access → 重放 /me 成功。
 * - 这精确复现了 design 的 D5(type 防混用) + D6(401 单飞 refresh) 两条运行时路径。
 */
import { expect, test, type Page } from '@playwright/test'

// seed.py 初始化的 dev 账号 (hash_password("gm_123456"))
const ADMIN_USER = 'admin'
const ADMIN_PWD = 'gm_123456'

/** 读取本地三 key + 当前路径 */
async function snapshot(page: Page): Promise<{
  token: string | null
  refresh_token: string | null
  device_id: string | null
}> {
  return page.evaluate(() => ({
    token: localStorage.getItem('token'),
    refresh_token: localStorage.getItem('refresh_token'),
    device_id: localStorage.getItem('device_id'),
  }))
}

/** 走真实 UI 登录并等待 fetchUser 完成 (顶栏显示用户名) */
async function loginViaUi(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder(/用户名/i).fill(ADMIN_USER)
  await page.getByPlaceholder(/密码/i).fill(ADMIN_PWD)
  await page.getByRole('button', { name: /登录/i }).click()
  // fetchUser 成功后 DefaultLayout 顶栏 .user-name-text 显示 username
  await expect(page.locator('.user-name-text')).toHaveText(ADMIN_USER, { timeout: 10000 })
}

test.describe('JWT 双 token 刷新机制', () => {
  // 共享 dev 账号 + 同一后端, 串行避免并发 refresh 竞态
  test.describe.configure({ mode: 'serial' })

  test('登录签发双 token (access + refresh + device_id) 并进入首页', async ({ page }) => {
    await loginViaUi(page)

    const s = await snapshot(page)
    // access/refresh 均为三段式 JWT
    expect(s.token, 'access_token 应存在').toBeTruthy()
    expect(s.token!.split('.').length).toBe(3)
    expect(s.refresh_token, 'refresh_token 应存在').toBeTruthy()
    expect(s.refresh_token!.split('.').length).toBe(3)
    expect(s.device_id, 'device_id 应存在').toBeTruthy()
  })

  test('access 被拒 → 拦截器单飞 refresh → 留在首页不跳登录', async ({ page }) => {
    await loginViaUi(page)
    const realRefresh = (await snapshot(page)).refresh_token!

    // 互换: access ← refresh_token。后端 type≠access 会拒, 触发 401 自动续期。
    // reload 让 useAuth 模块单例从 localStorage 重新读取互换后的 token。
    await page.evaluate((rt) => localStorage.setItem('token', rt), realRefresh)
    await page.reload()

    // 终态二选一: 续期成功(token ≠ 互换值) 或 被踢(URL=/login)。
    // 不能只判 token 非空: 互换进来的 refresh 本就非空, 会在续期完成前假通过。
    await page.waitForFunction(
      (rt) =>
        location.pathname === '/login' ||
        (localStorage.getItem('token') !== null && localStorage.getItem('token') !== rt),
      realRefresh,
      { timeout: 15000 },
    )

    const after = await snapshot(page)
    expect(page.url(), '不应跳登录').not.toMatch(/\/login/)
    expect(after.token, '应已写入新 access').toBeTruthy()
    expect(after.token, '新 access 应 ≠ 互换的 refresh').not.toEqual(realRefresh)
    // 续期后 /me 重放成功 → 顶栏仍显示 admin
    await expect(page.locator('.user-name-text')).toHaveText(ADMIN_USER, { timeout: 10000 })
  })

  test('refresh 失效 → 清会话并跳转登录', async ({ page }) => {
    await loginViaUi(page)
    const realRefresh = (await snapshot(page)).refresh_token!

    // access ← refresh(触发 /me 401), refresh ← 非法值(触发 /refresh 401)
    await page.evaluate((rt) => {
      localStorage.setItem('token', rt)
      localStorage.setItem('refresh_token', 'invalid.refresh.token')
    }, realRefresh)
    await page.reload()

    await page.waitForURL(/\/login/, { timeout: 15000 })
    const after = await snapshot(page)
    expect(after.token).toBeNull()
    expect(after.refresh_token).toBeNull()
  })

  test('登出吊销当前设备会话 → 跳登录 + 本地三 key 清空', async ({ page }) => {
    await loginViaUi(page)

    // hover 顶部用户区 → 点下拉项「退出登录」
    await page.locator('.user-trigger').hover()
    await page.getByText('退出登录').click()

    await page.waitForURL(/\/login/, { timeout: 10000 })
    const after = await snapshot(page)
    expect(after.token).toBeNull()
    expect(after.refresh_token).toBeNull()
    expect(after.device_id).toBeNull()
  })
})
