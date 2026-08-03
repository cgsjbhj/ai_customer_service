import { test, expect, type Page } from '@playwright/test'

/**
 * 聊天记录图片渲染 E2E (chat-image-to-cos 变更)
 *
 * 前置数据: 由 backend/scripts/seed_chat_image_e2e.py 幂等插入
 *   - collect_date = 昨天, roomid = "e2e-img-room", room_name = "E2E图片群"
 *   - messages_json 含 1 条 image(image_url 直链本仓库 public/e2e-test-image.svg) + 1 条 text
 *
 * 串行执行(serial mode), 与其它 E2E 一致: 真实后端 + 每个用例独立登录。
 * 页面 /chat-records onMounted 默认选中昨天, 与 seed 的 collect_date 对齐。
 */
test.describe.configure({ mode: 'serial' })

test.describe('ChatRecordView - 聊天记录图片渲染 E2E', () => {
  /** 登录辅助函数: 清空残留状态 → 填凭据 → 点登录 → 等 token 写入 localStorage */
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

  // ── TC1: 群列表 → 查看消息 → 图片缩略图 + 全屏预览 + 文本共存 ────────────
  test('TC1: 聊天记录 image 消息渲染缩略图、点击全屏预览且 text 消息不受影响', async ({
    page,
  }) => {
    await login(page)

    // 1. 导航到聊天记录页 (onMounted 默认选中昨天, 与 seed 的 collect_date 对齐)
    await page.goto('/chat-records')
    await page.waitForURL(/\/chat-records/)

    // 2. 群列表应出现 "E2E图片群"
    const groupRow = page.getByRole('row').filter({ hasText: 'E2E图片群' })
    await expect(groupRow).toBeVisible({ timeout: 10000 })

    // 3. 点击该行「查看」按钮 → 消息弹窗 (NModal)
    await groupRow.getByRole('button', { name: '查看' }).click()

    // 4. 断言 image 消息的缩略图可见 (ChatRecordView 的 NImage render 设了 alt="聊天图片")
    const thumbnail = page.locator('img[alt="聊天图片"]')
    await expect(thumbnail).toBeVisible({ timeout: 10000 })

    // 5. 点击缩略图 → 断言全屏预览可见 (naive-ui 图片预览容器)
    await thumbnail.click()
    await expect(page.locator('.n-image-preview')).toBeVisible({ timeout: 10000 })

    // 6. 断言 text 消息可见 (验证 text 消息不受 image 渲染影响)
    await expect(page.getByText('E2E文本消息')).toBeVisible()
  })
})
