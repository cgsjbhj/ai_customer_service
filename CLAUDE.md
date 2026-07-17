# 项目根目录 - 全栈协调指南

## 架构概述
这是一个 Monorepo 全栈应用：
- **后端**：`/backend`
- **前端**：`/frontend`

## 绝对红线 (Critical Rules)
1. **代码隔离**：修改后端代码时，绝对禁止改动 `/frontend` 目录；修改前端时，绝对禁止改动 `/backend` 目录。
2. **每次修改后必须跑测试**：对后端代码做了任何修改后，必须执行 `cd backend && .venv/bin/python3 -m pytest` 验证全部通过；对前端代码做了任何修改后，必须执行 `cd frontend && npx vitest run` 验证通过。如有失败，分析报告并修复后再提交。
3. **新增代码必须考虑测试**：新增端点/service/repository 后，同步补充 pytest 集成测试或单元测试。新增前端模块后，同步补充 vitest 单元测试。
4. **Spec开发**：必须使用OpenSpec进行开发,命令如下：/opsx:propose、/opsx:apply、/opsx:archive、/opsx:explore。
5. **代码分析优先使用 CodeGraph MCP**：进行以下任务时，第一步必须使用 CodeGraph MCP 工具（调用图/符号搜索/引用追踪等）：
   - 定位某个功能归属的服务或模块
   - 追踪函数调用链（谁调用了谁）
   - 查找函数/类定义及其所有引用位置
   - 修改代码前评估影响范围（哪些地方会被波及）
   仅当 CodeGraph 未覆盖具体细节时（如动态生成代码、配置文件字符串匹配、运行时注入逻辑），才回退使用 `grep` / `read_file` 等传统搜索方式。

## 测试命令速查

| 位置 | 命令 | 说明 |
|------|------|------|
| 后端全量 | `cd backend && .venv/bin/python3 -m pytest` | 跑全部 76+ 测试 |
| 后端全量+覆盖率 | `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70` | 含覆盖率报告，阈值 70% |
| 后端单文件 | `cd backend && .venv/bin/python3 -m pytest tests/integration/test_auth.py -v` | 指定文件 |
| 后端单测试 | `cd backend && .venv/bin/python3 -m pytest tests/integration/test_auth.py::TestLogin::test_login_success -v` | 指定测试 |
| 前端全量 | `cd frontend && npx vitest run` | 跑全部 12+ 测试 |
| 前端覆盖率 | `cd frontend && npx vitest run --coverage` | 含覆盖率报告 |
| 前端 E2E | `cd frontend && npx playwright test` | 需先启动后端 + `npx playwright install chromium` |

## 全局环境变量
- 所有敏感配置（数据库连接、密钥）必须通过 `.env` 文件注入，严禁硬编码。

## AI 自我验证工作流

修改代码后必须按以下步骤操作：

```
修改代码 → 跑测试 → 全部通过？→ 是 → 完成
                  ↓ 否
             分析失败报告 → 修复代码 → 再跑测试
```

**禁止**在测试失败的情况下提交或报告完成。

---
*详细的后端开发规范请查阅 `backend/CLAUDE.md`*
*详细的前端开发规范请查阅 `frontend/CLAUDE.md`*


## Spec规范
1. Openspec文档应该放在本项目根目录下
2. 所有 openspec 命令都加 cd 项目根目录 && 前缀
