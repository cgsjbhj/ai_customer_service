import { test, expect, type Page } from '@playwright/test'
import { writeFileSync, unlinkSync, existsSync } from 'fs'

/**
 * 知识库导入 E2E (knowledge-import-via-cos 变更)
 *
 * 验证前端异步语义 + COS 端到端链路:
 * 1. 上传文件 → message.success「导入任务已提交，后台处理中」(Group 8.2 核心改动)
 * 2. 等消费者 download_bytes 解析 → 列表搜到新知识 → 删除联动
 *
 * 串行执行(serial): TC2 删除依赖 TC1 导入产生的数据。
 */
const FIXTURE = '/tmp/e2e_kn_import.txt'
const MARKER = 'e2eCosMarker'

test.describe.configure({ mode: 'serial' })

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

test.describe('KnowledgeView - 知识库导入 E2E (COS 链路)', () => {
  test.beforeAll(() => {
    writeFileSync(FIXTURE, `${MARKER} Q1\n${MARKER} A1\n${MARKER} Q2\n${MARKER} A2\n`)
  })

  test.afterAll(() => {
    if (existsSync(FIXTURE)) unlinkSync(FIXTURE)
  })

  // TC1: 导入交互 + 异步提示文案 (Group 8.2: 移除 result.success/skipped, 改 message.success)
  test('TC1: 上传文件后提示「导入任务已提交，后台处理中」', async ({ page }) => {
    await login(page)
    await page.goto('/knowledge')
    await page.waitForURL(/\/knowledge/)

    // 打开导入对话框
    await page.getByRole('button', { name: '导入知识' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByText('导入知识')).toBeVisible({ timeout: 5000 })

    // 选择文件 (NUpload 隐藏 input)
    await dialog.locator('.n-upload input[type=file]').setInputFiles(FIXTURE)
    // 知识库 ID 填唯一值
    await dialog.getByPlaceholder('请输入知识库 ID').fill('e2e-cos-kb')
    // 确认导入
    await dialog.getByRole('button', { name: '确认导入' }).click()

    // 核心断言: 异步提示文案
    await expect(page.getByText('导入任务已提交，后台处理中')).toBeVisible({ timeout: 10000 })
  })

  // TC2: 消费者异步解析后列表可见 + 删除联动 ref_count
  test('TC2: 消费者解析后列表可见新知识并可删除', async ({ page }) => {
    await login(page)
    await page.goto('/knowledge')
    await page.waitForURL(/\/knowledge/)

    // 等待消费者 download_bytes + 解析 + 写库 (与接口测试一致 ~10s, 留余量)
    await page.waitForTimeout(12000)

    // 用 marker 搜索定位新导入的知识
    await page.getByPlaceholder('原始文本搜索').fill(MARKER)
    await page.getByRole('button', { name: '搜索' }).click()

    // 表格出现含 marker 的行
    const row = page.getByRole('row').filter({ hasText: MARKER }).first()
    await expect(row).toBeVisible({ timeout: 15000 })

    // 删除该行 (NPopconfirm 确认)
    await row.getByRole('button', { name: '删除' }).click()
    await expect(page.getByText('确认物理删除该条知识？')).toBeVisible()
    await page.getByRole('button', { name: /^确认$/ }).click()

    // 删除成功提示
    await expect(page.getByText('删除成功')).toBeVisible({ timeout: 10000 })
  })
})
