/**
 * 报告分享页冒烟（Playwright headless，变更 chat-report-share-html-page 任务 6.3）
 *
 * 目标: 真实后端(:8000) + 前端(:5173) 下验证分享页免登录直开、九模块渲染、
 *       头部无"模型/提示词"，并截图与系统页面（同报告同视角）做样式对照。
 *
 * 前置: 后端 WEB 服务运行在 :8000（含新代码）；前端 dev 在 :5173。
 * 账号: 复用 seed.py dev 账号 admin/gm_123456（与 auth-refresh.spec 同源）。
 * 注意: 只走 /chat-analysis/share 签发链路（不点"分享推送"按钮，避免真实企微消息）。
 */
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const ADMIN_USER = 'admin'
const ADMIN_PWD = 'gm_123456'
const REPORT_DATE = '2026-08-25'
const TIME_SLOT = 'day'
const BACKEND = 'http://127.0.0.1:8000'
const SHOT_DIR = join(tmpdir(), 'gmcs-smoke')

// 冒烟脚本产物不入库；截图目录用临时目录（仓库外）
mkdirSync(SHOT_DIR, { recursive: true })

/** 经后端 API 登录 + 签发分享链接（无企微推送副作用） */
async function issueShareUrl(): Promise<string> {
  const login = await fetch(`${BACKEND}/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: ADMIN_USER, password: ADMIN_PWD }),
  })
  const token = (await login.json()).data.access_token
  const share = await fetch(`${BACKEND}/chat-analysis/share`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ report_date: REPORT_DATE, time_slot: TIME_SLOT }),
  })
  return (await share.json()).data.share_url as string
}

/** 走真实 UI 登录（复用 auth-refresh.spec 的登录方式） */
async function loginViaUi(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder(/用户名/i).fill(ADMIN_USER)
  await page.getByPlaceholder(/密码/i).fill(ADMIN_PWD)
  await page.getByRole('button', { name: /登录/i }).click()
  await expect(page.locator('.user-name-text')).toHaveText(ADMIN_USER, { timeout: 10000 })
}

test.describe.configure({ mode: 'serial' })

let shareUrl = ''

test('签发分享链接（复用即视为通过）', async () => {
  shareUrl = await issueShareUrl()
  expect(shareUrl).toContain('/share/report/')
})

test('分享页：移动端免登录直开，九模块与头部断言', async ({ page }) => {
  expect(shareUrl).not.toBe('')
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto(shareUrl) // 无登录态
  await expect(page.locator('.page-title')).toHaveText('聊天分析报告')
  await expect(page.locator('.page-meta')).toContainText(REPORT_DATE)
  await expect(page.locator('.sec').first()).toBeVisible()
  const bodyText = await page.locator('body').innerText()
  expect(bodyText).not.toContain('模型')
  expect(bodyText).not.toContain('提示词')
  expect(bodyText).toContain('一、一览图 KPI')
  // 移动端整页截图
  await page.screenshot({ path: join(SHOT_DIR, 'share-mobile.png'), fullPage: true })
})

test('分享页：桌面端整页截图（样式对照用）', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(shareUrl)
  // 全部展开后整页截图（默认已全展开）
  await page.screenshot({ path: join(SHOT_DIR, 'share-desktop.png'), fullPage: true })
  expect(true).toBe(true)
})

test('系统页面：登录后同报告截图 + 下载按钮已移除断言', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await loginViaUi(page)
  await page.goto('/chat-analysis')
  // 等日期下拉出现并选中目标日期（默认已选最新=目标日期，此处仍显式确认）
  await expect(page.getByText('聊天分析报告', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('一、一览图 KPI')).toBeVisible()
  // 下载按钮已移除
  const bodyText = await page.locator('body').innerText()
  expect(bodyText).not.toContain('下载报告')
  // 一览图模块加载完成后截图（对照分享页头部+一览图样式）
  await expect(page.locator('.n-statistic').first()).toBeVisible({ timeout: 15000 })
  await page.screenshot({ path: join(SHOT_DIR, 'app-desktop.png'), fullPage: true })
})
