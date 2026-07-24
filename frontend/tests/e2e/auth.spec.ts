import { test, expect } from "@playwright/test";

test.describe("Auth Flow", () => {
  test("should show login page and display validation errors", async ({ page }) => {
    await page.goto("/login");

    // 页面应显示登录按钮
    await expect(page.getByRole("button", { name: /登录/i })).toBeVisible();

    // 提交空表单应显示校验提示
    await page.getByRole("button", { name: /登录/i }).click();
    await expect(page.locator(".n-form-item-feedback__line")).toBeVisible();
  });

  test("should redirect to login when accessing protected route without token", async ({ page }) => {
    await page.goto("/users");
    // 未登录应重定向到 /login
    await page.waitForURL(/\/login/);
    await expect(page.getByRole("button", { name: /登录/i })).toBeVisible();
  });

  test("should fail login with wrong credentials", async ({ page }) => {
    await page.goto("/login");

    await page.getByPlaceholder(/用户名/i).fill("nonexistent");
    await page.getByPlaceholder(/密码/i).fill("wrong-password");
    await page.getByRole("button", { name: /登录/i }).click();

    // 登录失败应显示错误消息
    await expect(page.locator(".n-message")).toBeVisible();
  });
});
