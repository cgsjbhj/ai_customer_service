import { test, expect, type Page, request as pwRequest } from '@playwright/test'
import { writeFileSync, unlinkSync, existsSync } from 'fs'

/**
 * 知识库手工新增 QA / 单条编辑 E2E (knowledge-qa-manage 变更, 任务 8.2 用户流程)
 *
 * 覆盖场景 (执行顺序有讲究, 串行依赖):
 * TC1 登录 → 「新增 QA」按钮 → 对话框出现
 * TC2 字数计数: 问题 n/500 与 回答 n/5000 (show-count 渲染文本断言)
 * TC3 提交合法 QA → 「新增成功」→ 列表 keyword 搜索可见
 * TC4 重复拦截: 再次提交与 TC3 完全相同的内容 → 「内容重复」提示, 对话框不关闭, 列表仍 1 条
 *     ⚠️ 必须先于编辑用例执行: 编辑会重写 original_text, 之后同内容查重不再命中
 * TC5 编辑双框 (QA 形态): 问题/回答两个输入框 → 改回答 → 保存 → 列表文本已更新
 * TC6 编辑单框 (纯文本形态): 导入非 FAQ 前缀 txt (fallback 切分 question 为空) →
 *     编辑显示单个原始文本框 → 修改 → 保存成功
 * TC7 超长拦截: 问题键入 >500 字符 → maxlength 截断为 500, 计数显示 500 / 500
 *
 * 清理: afterAll 经 API 物理删除本测试创建的全部条目 (marker 前缀检索), list 复查无残留。
 */
const TS = Date.now()
const QA_MARKER = `e2e_qa_${TS}`
const QA_QUESTION = `${QA_MARKER} 如何开发票`
const QA_ANSWER = `${QA_MARKER} 进入订单详情点击开票`
const QA_ANSWER_EDITED = `${QA_MARKER}_edited 回答已被编辑`
const PLAIN_MARKER = `e2e_plain_${TS}`
const PLAIN_FIXTURE = '/tmp/e2e_kn_qa_plain.txt'
const PLAIN_ORIGINAL = `${PLAIN_MARKER} 这是一段用于验证纯文本编辑形态的原始文本内容, 不含问答结构前缀, 导入时走字符回退切分。`
const PLAIN_EDITED = `${PLAIN_MARKER}_edited 纯文本已被 E2E 编辑`
const QA_KB_ID = 'e2e-qa-kb'
const API_ORIGIN = 'http://localhost:8000'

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

/** 打开新增 QA 对话框并返回 dialog 定位器 */
async function openCreateDialog(page: Page): Promise<ReturnType<Page['getByRole']>> {
  await page.goto('/knowledge')
  await page.waitForURL(/\/knowledge/)
  await page.getByRole('button', { name: '新增 QA' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('新增 QA')).toBeVisible({ timeout: 5000 })
  return dialog
}

/** 在表格中按 keyword 搜索并返回含该文本的行定位器 */
async function searchRow(page: Page, keyword: string): Promise<ReturnType<Page['getByRole']>> {
  await page.getByPlaceholder('原始文本搜索').fill(keyword)
  await page.getByRole('button', { name: '搜索' }).click()
  return page.getByRole('row').filter({ hasText: keyword }).first()
}

test.describe('KnowledgeView - 手工新增 QA 与单条编辑 E2E', () => {
  test.afterAll(async () => {
    // API 清理: 直连后端登录拿 token, 按 marker 检索并物理删除, list 复查无残留
    const ctx = await pwRequest.newContext({ baseURL: API_ORIGIN })
    const loginResp = await ctx.post('/login', {
      data: { username: 'admin', password: 'gm_123456' },
    })
    expect(loginResp.status()).toBe(200)
    const token = ((await loginResp.json()) as { data: { access_token: string } }).data.access_token
    const headers = { Authorization: `Bearer ${token}` }

    for (const marker of [QA_MARKER, PLAIN_MARKER]) {
      const listResp = await ctx.post('/knowledge/list', {
        headers,
        data: { keyword: marker, page_size: 100 },
      })
      expect(listResp.status()).toBe(200)
      const listJson = (await listResp.json()) as {
        code: number
        data: { items: { id: number }[] }
      }
      expect(listJson.code).toBe(0)
      for (const item of listJson.data.items) {
        const delResp = await ctx.post('/knowledge/delete', { headers, data: { id: item.id } })
        expect(delResp.status()).toBe(200)
        expect(((await delResp.json()) as { code: number }).code).toBe(0)
      }
      // 复查无残留
      const recheck = await ctx.post('/knowledge/list', {
        headers,
        data: { keyword: marker, page_size: 100 },
      })
      const recheckJson = (await recheck.json()) as { data: { items: unknown[] } }
      expect(recheckJson.data.items).toHaveLength(0)
    }
    await ctx.dispose()
    if (existsSync(PLAIN_FIXTURE)) unlinkSync(PLAIN_FIXTURE)
  })

  // TC1: 「新增 QA」按钮 → 对话框出现
  test('TC1: 点击「新增 QA」后对话框出现', async ({ page }) => {
    await login(page)
    const dialog = await openCreateDialog(page)
    await expect(dialog.getByPlaceholder('请输入问题')).toBeVisible()
    await expect(dialog.getByPlaceholder('请输入回答')).toBeVisible()
    await dialog.getByRole('button', { name: '取消' }).click()
    await expect(dialog).not.toBeVisible()
  })

  // TC2: 字数计数 (show-count 渲染文本)
  test('TC2: 问题/回答输入后可见 n/500 与 n/5000 计数', async ({ page }) => {
    await login(page)
    const dialog = await openCreateDialog(page)

    const question = dialog.getByPlaceholder('请输入问题')
    await question.fill(`${QA_MARKER} 问`)
    // 问题计数: max 500, 截取渲染文本正则断言 (5000 结尾不匹配 $)
    await expect(dialog.getByText(/\d+\s*\/\s*500\s*$/)).toBeVisible()

    const answer = dialog.getByPlaceholder('请输入回答')
    await answer.fill(`${QA_MARKER} 答`)
    // 回答计数: max 5000
    await expect(dialog.getByText(/\d+\s*\/\s*5000/)).toBeVisible()

    await dialog.getByRole('button', { name: '取消' }).click()
  })

  // TC3: 提交合法 QA → 成功提示 → 列表可见
  test('TC3: 提交合法 QA 成功且列表可见', async ({ page }) => {
    await login(page)
    const dialog = await openCreateDialog(page)

    await dialog.getByPlaceholder('请输入问题').fill(QA_QUESTION)
    await dialog.getByPlaceholder('请输入回答').fill(QA_ANSWER)
    // 知识库 ID 默认 'default', 保持不动
    await dialog.getByRole('button', { name: '确认新增' }).click()

    await expect(page.getByText('新增成功')).toBeVisible({ timeout: 10000 })
    await expect(dialog).not.toBeVisible()

    // 列表 keyword 搜索过滤定位新条目
    const row = await searchRow(page, QA_MARKER)
    await expect(row).toBeVisible({ timeout: 10000 })
  })

  // TC4: 重复拦截 (与 TC3 完全相同的内容, 必须先于编辑用例)
  test('TC4: 重复内容被拦截且对话框不关闭', async ({ page }) => {
    await login(page)
    const dialog = await openCreateDialog(page)

    await dialog.getByPlaceholder('请输入问题').fill(QA_QUESTION)
    await dialog.getByPlaceholder('请输入回答').fill(QA_ANSWER)
    await dialog.getByRole('button', { name: '确认新增' }).click()

    // 后端查重业务错误 → 错误 toast; 对话框保持打开 (未写入)
    // 注: toast 实测弹两次 (request.ts 拦截器与 view catch 各弹一次, 前端重复提示 UX 缺陷),
    // 断言取 first() 只验证「重复被拦截」语义, 双弹问题另行报告
    await expect(page.getByText('内容重复, 请勿重复录入').first()).toBeVisible({ timeout: 10000 })
    await expect(dialog).toBeVisible()

    // 「未自动关闭」语义已验证, 主动取消关闭后确认列表无重复写入
    await dialog.getByRole('button', { name: '取消' }).click()
    await expect(dialog).not.toBeVisible()

    // 列表中该内容仍只有 1 条 (重复请求未写入)
    await searchRow(page, QA_MARKER)
    const rows = page.getByRole('row').filter({ hasText: QA_MARKER })
    await expect(rows).toHaveCount(1)
  })

  // TC5: 编辑双框 (QA 形态) → 改回答 → 列表文本已更新
  test('TC5: QA 形态编辑出现双输入框且回答可更新', async ({ page }) => {
    await login(page)
    await page.goto('/knowledge')
    await page.waitForURL(/\/knowledge/)

    const row = await searchRow(page, QA_MARKER)
    await expect(row).toBeVisible({ timeout: 10000 })

    await row.getByRole('button', { name: '编辑' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByText('编辑知识')).toBeVisible({ timeout: 5000 })

    // QA 形态: 问题 + 回答两个输入框同时出现
    const questionBox = dialog.getByPlaceholder('请输入问题')
    const answerBox = dialog.getByPlaceholder('请输入回答')
    await expect(questionBox).toBeVisible()
    await expect(answerBox).toBeVisible()
    await expect(questionBox).toHaveValue(QA_QUESTION)
    await expect(answerBox).toHaveValue(QA_ANSWER)

    // 修改回答并保存
    await answerBox.fill(QA_ANSWER_EDITED)
    await dialog.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText('编辑成功')).toBeVisible({ timeout: 10000 })
    await expect(dialog).not.toBeVisible()

    // 列表中回答文本已更新
    const editedRow = await searchRow(page, QA_ANSWER_EDITED)
    await expect(editedRow).toBeVisible({ timeout: 10000 })
  })

  // TC6: 编辑单框 (纯文本形态) — 导入非 FAQ 前缀 txt 造一条 question 为空的条目
  test('TC6: 纯文本形态编辑显示单个原始文本框', async ({ page }) => {
    writeFileSync(PLAIN_FIXTURE, `${PLAIN_ORIGINAL}\n`)
    await login(page)
    await page.goto('/knowledge')
    await page.waitForURL(/\/knowledge/)

    // 导入纯文本 txt (无 问题:/答案: 前缀 → fallback 切分, question 为空)
    await page.getByRole('button', { name: '导入知识' }).click()
    const importDialog = page.getByRole('dialog')
    await expect(importDialog.getByText('导入知识')).toBeVisible({ timeout: 5000 })
    await importDialog.locator('.n-upload input[type=file]').setInputFiles(PLAIN_FIXTURE)
    await importDialog.getByPlaceholder('请输入知识库 ID').fill(QA_KB_ID)
    await importDialog.getByRole('button', { name: '确认导入' }).click()
    await expect(page.getByText('导入任务已提交，后台处理中')).toBeVisible({ timeout: 10000 })

    // 等消费者异步解析写库 (~10s, 留余量), 再搜索定位
    await page.waitForTimeout(12000)
    const row = await searchRow(page, PLAIN_MARKER)
    await expect(row).toBeVisible({ timeout: 15000 })

    // 编辑: 纯文本形态 → 单个「原始文本」输入框, 无问题/回答双框
    await row.getByRole('button', { name: '编辑' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByText('编辑知识')).toBeVisible({ timeout: 5000 })
    const originalBox = dialog.getByPlaceholder('原始文本内容')
    await expect(originalBox).toBeVisible()
    await expect(dialog.getByPlaceholder('请输入问题')).toHaveCount(0)
    await expect(dialog.getByPlaceholder('请输入回答')).toHaveCount(0)
    await expect(originalBox).toHaveValue(PLAIN_ORIGINAL)

    // 修改文本并保存 (纯文本形态仅传 original_text)
    await originalBox.fill(PLAIN_EDITED)
    await dialog.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText('编辑成功')).toBeVisible({ timeout: 10000 })
    await expect(dialog).not.toBeVisible()

    // 列表中文本已更新
    const editedRow = await searchRow(page, PLAIN_EDITED)
    await expect(editedRow).toBeVisible({ timeout: 10000 })
  })

  // TC7: 超长拦截 — 问题键入 >500 字符, maxlength 截断为 500
  test('TC7: 问题超长被 maxlength 截断为 500 字符', async ({ page }) => {
    await login(page)
    const dialog = await openCreateDialog(page)

    // 键盘逐字输入模拟真实用户 (浏览器强制执行 maxlength)
    const questionBox = dialog.getByPlaceholder('请输入问题')
    await questionBox.click()
    await questionBox.pressSequentially('长'.repeat(600))

    const value = await questionBox.inputValue()
    expect(value.length).toBe(500)
    await expect(dialog.getByText(/^\s*500\s*\/\s*500\s*$/)).toBeVisible()

    // 取消关闭, 不产生写入
    await dialog.getByRole('button', { name: '取消' }).click()
    await expect(dialog).not.toBeVisible()
  })
})
