import { test, expect } from '@playwright/test'

/**
 * 外部用户管理 E2E 测试
 *
 * 串行执行（serial mode），避免编辑/删除操作导致的数据竞争。
 * 每个 test 独立登录后直接导航到 /wecom-users。
 * 登录检测通过 window.localStorage 中 token 的出现来判断。
 */
test.describe.configure({ mode: 'serial' })

test.describe('WecomUserView - 外部用户管理 E2E', () => {
  /** 登录辅助函数：清除旧状态 → 填凭据 → 点击登录 → 等 token */
  async function login(page: any) {
    // 清除可能的残留 token，确保干净的登录流程
    await page.goto('/login')
    // 等待登录页渲染
    await expect(page.getByPlaceholder('请输入用户名')).toBeVisible({ timeout: 10000 })

    // 填充凭据
    await page.getByPlaceholder('请输入用户名').fill('admin')
    await page.getByPlaceholder('请输入密码').fill('gm_123456')

    // 点击登录
    await page.getByRole('button', { name: /登录/i }).click()

    // 等待 token 出现在 localStorage (表示登录 API 成功返回)
    await page.waitForFunction(
      () => {
        return localStorage.getItem('token') !== null && localStorage.getItem('token') !== ''
      },
      { timeout: 15000 },
    )
  }

  // ── TC1: 登录 + 导航 + 验证 3 条预置数据 ────────────
  test('TC1: 登录后导航到外部用户页面并显示预置数据', async ({ page }) => {
    await login(page)

    // 导航到外部用户页面
    await page.goto('/wecom-users')
    await page.waitForURL(/\/wecom-users/)
    await expect(page.getByText('外部用户').first()).toBeVisible()

    // 等待数据加载完毕——张三出现即 table 已加载
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })

    // 验证 3 条预置数据均可见
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible()
    await expect(page.getByRole('cell', { name: '李四' })).toBeVisible()
    await expect(page.getByRole('cell', { name: '王五' })).toBeVisible()
  })

  // ── TC2: 按用户类型过滤 ────────────────────────────
  test('TC2: 按用户类型过滤只显示客户', async ({ page }) => {
    await login(page)
    await page.goto('/wecom-users')
    await page.waitForURL(/\/wecom-users/)
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })

    // 点击"用户类型" NSelect 触发器
    await page.locator('.n-base-selection-label').filter({ hasText: '用户类型' }).click()

    // 从下拉菜单选择"客户"
    const menu = page.locator('.n-select-menu')
    await expect(menu).toBeVisible()
    await menu.getByText('客户').click()

    // 等待表格更新——只显示李四
    await expect(page.getByRole('cell', { name: '李四' })).toBeVisible({ timeout: 10000 })
    await expect(page.getByRole('cell', { name: '张三' })).not.toBeVisible()
    await expect(page.getByRole('cell', { name: '王五' })).not.toBeVisible()
  })

  // ── TC3: 模糊搜索用户名称 ──────────────────────────
  test('TC3: 模糊搜索名称返回正确结果', async ({ page }) => {
    await login(page)
    await page.goto('/wecom-users')
    await page.waitForURL(/\/wecom-users/)
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })

    // 在用户名称输入框输入"张"，点搜索
    await page.getByPlaceholder('用户名称').fill('张')
    await page.getByRole('button', { name: '搜索' }).click()

    // 只显示张三
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })
    await expect(page.getByRole('cell', { name: '李四' })).not.toBeVisible()
    await expect(page.getByRole('cell', { name: '王五' })).not.toBeVisible()

    // 清空搜索恢复全部
    await page.getByPlaceholder('用户名称').fill('')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })
    await expect(page.getByRole('cell', { name: '李四' })).toBeVisible()
    await expect(page.getByRole('cell', { name: '王五' })).toBeVisible()
  })

  // ── TC4: 编辑用户 ──────────────────────────────────
  test('TC4: 编辑用户——修改名称和租户ID', async ({ page }) => {
    await login(page)
    await page.goto('/wecom-users')
    await page.waitForURL(/\/wecom-users/)
    await expect(page.getByRole('cell', { name: '张三' })).toBeVisible({ timeout: 10000 })

    // 找到张三行并点"编辑"
    const zhangSanRow = page.getByRole('row').filter({ hasText: '张三' })
    await zhangSanRow.getByRole('button', { name: '编辑' }).click()

    // 断言弹窗打开
    await expect(page.getByRole('dialog').getByText('编辑外部用户')).toBeVisible()

    // 断言只有三个可编辑字段
    const formLabels = page.locator('.n-form-item-label')
    await expect(formLabels.filter({ hasText: '用户类型' })).toBeVisible()
    await expect(formLabels.filter({ hasText: '用户名称' })).toBeVisible()
    await expect(formLabels.filter({ hasText: '租户 ID' })).toBeVisible()

    // 断言不可编辑字段不存在
    await expect(formLabels.filter({ hasText: '微信用户 ID' })).not.toBeVisible()
    await expect(formLabels.filter({ hasText: '群名称' })).not.toBeVisible()

    // 修改名称和租户ID
    await page.getByPlaceholder('请输入用户名称').fill('张三改后')
    await page.getByPlaceholder('租户编号').fill('999')

    // 点保存
    await page.getByRole('button', { name: '保存' }).click()

    // 期望成功提示 + 表格重载后显示"张三改后"
    await expect(page.getByText('编辑成功')).toBeVisible()
    await expect(page.getByRole('cell', { name: '张三改后' })).toBeVisible({ timeout: 10000 })
  })

  // ── TC5: 删除用户（带确认） ──────────────────────────
  test('TC5: 删除用户——带 NPopconfirm 确认后删除', async ({ page }) => {
    await login(page)
    await page.goto('/wecom-users')
    await page.waitForURL(/\/wecom-users/)
    await expect(page.getByRole('cell', { name: '王五' })).toBeVisible({ timeout: 10000 })

    // 找到王五行并点"删除"
    const wangWuRow = page.getByRole('row').filter({ hasText: '王五' })
    await wangWuRow.getByRole('button', { name: '删除' }).click()

    // NPopconfirm 出现确认气泡
    await expect(page.getByText('确认删除该外部用户？')).toBeVisible()

    // 点"确认"按钮
    await page.getByRole('button', { name: /^确认$/ }).click()

    // 期望删除成功提示
    await expect(page.getByText('删除成功')).toBeVisible()

    // 王五不再出现在表格
    await expect(page.getByRole('cell', { name: '王五' })).not.toBeVisible()
  })
})
