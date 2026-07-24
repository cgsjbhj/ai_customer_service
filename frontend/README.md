# GMCustomerService Frontend

Vue 3 + TypeScript + Vite 前端工程。

## 环境要求

- Node.js >= 20
- 包管理器：**Yarn**（版本经 Corepack 由 `package.json` 的 `packageManager` 字段锁定，无需手动全局安装）

## 本地启动

```bash
yarn install    # 安装依赖（首次克隆或拉取新依赖后执行）
yarn dev        # 启动开发服务器
```

> 首次使用若提示找不到 yarn，执行一次 `corepack enable` 即可；Corepack 会按 `packageManager` 字段自动拉取对应 Yarn 版本。

## 依赖管理

统一使用 **Yarn** 管理依赖，**禁止混用 npm / pnpm**：

```bash
yarn add <pkg>          # 新增生产依赖
yarn add -D <pkg>       # 新增开发依赖
yarn remove <pkg>       # 移除依赖
```

## 常用脚本

| 命令              | 说明                         |
| ----------------- | ---------------------------- |
| `yarn dev`        | 启动开发服务器               |
| `yarn build`      | 生产构建（先类型检查再构建） |
| `yarn preview`    | 本地预览构建产物             |
| `yarn type-check` | 仅运行类型检查               |
| `yarn lint`       | ESLint 检查并自动修复        |
| `yarn format`     | Prettier 全量格式化          |
