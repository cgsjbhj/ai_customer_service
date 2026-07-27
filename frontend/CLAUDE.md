# CLAUDE.md

> 全局交互规范见根目录 `CLAUDE.md`；本文件仅述 frontend 本身。

## 项目定位

Vue 3 + TypeScript 驱动的 AI 客服前端。

## 技术栈

Vue 3（`<script setup>`）· TypeScript（strict）· Naive UI · Vue Router 4 · Axios · Tailwind CSS v4 · Vite · ESLint（flat config）· Prettier · Yarn

## 常用命令

均在 `frontend/` 下执行：

| 操作     | 命令              |
| -------- | ----------------- |
| 安装依赖 | `yarn install`    |
| 启动开发 | `yarn dev`        |
| 构建     | `yarn build`      |
| 预览     | `yarn preview`    |
| Lint     | `yarn lint`       |
| 格式化   | `yarn format`     |
| 类型检查 | `yarn type-check` |

## 目录结构

| 目录               | 用途                                 |
| ------------------ | ------------------------------------ |
| `src/api/`         | Axios 实例（`request.ts`）+ 业务模块 |
| `src/router/`      | 路由表与守卫                         |
| `src/views/`       | 页面视图（懒加载）                   |
| `src/layouts/`     | 布局组件                             |
| `src/components/`  | 通用组件                             |
| `src/plugins/`     | Naive UI 注册与离散 API              |
| `src/styles/`      | 全局样式（Tailwind 入口）            |
| `src/composables/` | 组合函数                             |

## 关键约定

- **优先使用组件/框架原生能力**：Naive UI、Vue Router、Axios 等库自带的 API 和方法优先使用，禁止自己造轮子（如手动 DOM 操作替代 NScrollbar.scrollTo、手写状态管理替代 Vue reactive/ref、手写 HTTP 替代 Axios interceptor）。除非用户明确要求或证明原生方法无法满足需求。
- **路由**：`createWebHistory`，视图懒加载（`() => import(...)`），全局守卫在 `router/index.ts` 维护。
- **请求**：统一走 `src/api/request.ts` 导出的 Axios 实例；`baseURL` 取自 `VITE_API_BASE_URL`（env 控制），禁止硬编码后端地址。
- **响应契约**：后端返回 `{code, msg, data}`；`code===0` 自动解包返回 `data`，非零自动抛错并弹 `message.error`。
- **Naive UI**：组件在 `plugins/naive-ui.ts` 显式注册，离散 API（`message/dialog/notification/loadingBar`）从该模块导入；不要在业务文件全量 `import 'naive-ui'`。
- **Tailwind**：v4 + `@tailwindcss/vite`；**关闭 preflight** 避免覆盖 Naive UI 默认样式（见 `src/styles/main.css`）；工具类在 `<template>` 中直接使用。
- **路径别名**：`@` → `src/*`（Vite + tsconfig 双端对齐）。
- **环境变量**：`VITE_` 前缀变量走 `.env.development`/`.env.production`，禁止提交真实值到仓库。

## 测试规范（AI 强制执行）

### 测试基础设施

测试基于 **Vitest + @vue/test-utils + jsdom**，配置在 `vitest.config.ts`：

- **环境**：jsdom（模拟浏览器 DOM）
- **覆盖率**：@vitest/coverage-v8（`npx vitest run --coverage`）

前端 E2E 测试基于 **Playwright**，配置在 `playwright.config.ts`。

### 跑测试

```bash
# 单元测试全量
npx vitest run

# 单元测试 watch 模式（开发时）
npx vitest

# 单元测试 + 覆盖率
npx vitest run --coverage

# 指定文件
npx vitest run tests/unit/request.spec.ts

# E2E 测试（需先启动后端 + 安装浏览器）
npx playwright test
# 首次运行前需安装浏览器:
npx playwright install chromium
```

### 测试文件组织

| 目录          | 测试类型                         | 运行器     |
| ------------- | -------------------------------- | ---------- |
| `tests/unit/` | 单元测试（composable、工具函数） | Vitest     |
| `tests/e2e/`  | 端到端测试（页面流程）           | Playwright |

### 新增测试的规则

1. **新增 composable/工具函数**：在 `tests/unit/` 中补充 vitest 测试
2. **新增 API 模块**：在 `tests/unit/` 中补充 mock axios 的拦截器测试
3. **新增页面/路由**：在 `tests/e2e/` 中补充 Playwright 测试
4. **修改 request.ts**：必须运行 `npx vitest run tests/unit/request.spec.ts` 验证
5. **修改 useAuth.ts**：必须运行 `npx vitest run tests/unit/useAuth.spec.ts` 验证

### AI 修改代码后的强制流程

```bash
# Step 1: 运行全量单元测试
npx vitest run

# Step 2: 如果失败，分析 vitest 输出的 FAIL 详情
# Step 3: 修复失败测试或代码
# Step 4: 重复 Step 1-3 直到全部通过
# Step 5: 如果涉及页面流程变更，运行 E2E 测试
npx playwright test
```
