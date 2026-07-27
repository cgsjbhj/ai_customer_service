import { test, expect } from '@playwright/test'

test.describe('注册导航', () => {
  test('点击立即注册应跳转到注册页', async ({ page }) => {
    await page.goto('/login')

    // 定位并点击"立即注册"链接(语义定位 + 文案唯一)
    await page.getByRole('link', { name: '立即注册' }).click()
    // 断言终点 URL(router-link 跳转异步,toHaveURL 的 auto-waiting 会等导航完成)
    await expect(page).toHaveURL(/\/register/)
  })
})
