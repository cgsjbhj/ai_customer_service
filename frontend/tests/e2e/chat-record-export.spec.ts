import { test, expect, type Page } from '@playwright/test'

/**
 * 群聊记录导出 E2E (chat-record-export 变更)
 *
 * 验证端到端链路: 登录 → 群聊记录页 → 点「导出当日记录」→ 浏览器下载 xlsx。
 * 页面 /chat-records onMounted 默认选中昨天, 导出 filename = chat_records_{昨天}.xlsx。
 * headless 运行, 与其它 E2E 一致: 真实后端 + 独立登录。
 */
test.describe.configure({ mode: 'serial' })

test.describe('ChatRecordView - 群聊记录导出 E2E', () => {
  /** 登录辅助: 清空残留 → 填凭据 → 点登录 → 等 token 写入 localStorage */
  async function login(page: Page): Promise<void> {
    await page.goto('/login')
    await expect(page.getByPlaceholder('请输入用户名')).toBeVisible({ timeout: 10000 })

    await page.getByPlaceholder('请输入用户名').fill('admin')
    await page.getByPlaceholder('请输入密码').fill('gm_123456')

    await page.getByRole('button', { name: /登录/i }).click()

    await page.waitForFunction(
      () => localStorage.getItem('token') !== null && localStorage.getItem('token') !== '',
      { timeout: 15000 },
    )
  }

  /** 本地时区昨天的 yyyy-MM-dd (与 ChatRecordView getDateString 对齐) */
  function yesterdayISO(): string {
    const d = new Date()
    d.setDate(d.getDate() - 1)
    const pad = (n: number) => n.toString().padStart(2, '0')
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  }

  // ── TC1: 点导出 → 浏览器下载 xlsx, 文件名正确 ────────────────────────
  test('TC1: 点「导出当日记录」触发 xlsx 下载且文件名正确', async ({ page }) => {
    await login(page)

    // 导航到聊天记录页 (onMounted 默认选中昨天)
    await page.goto('/chat-records')
    await page.waitForURL(/\/chat-records/)

    // 等导出按钮可见且可点 (selectedDate 设好后 enabled)
    const exportBtn = page.getByRole('button', { name: /导出当日记录/ })
    await expect(exportBtn).toBeVisible({ timeout: 10000 })
    await expect(exportBtn).toBeEnabled({ timeout: 10000 })

    // 监听下载事件并点击
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 20000 }),
      exportBtn.click(),
    ])

    // 断言文件名 = chat_records_{昨天}.xlsx (证明前端把昨天 ISO 传给后端 + 用返回 filename 下载)
    expect(download.suggestedFilename()).toBe(`chat_records_${yesterdayISO()}.xlsx`)
  })
})
