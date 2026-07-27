# 项目根目录 - 全栈协调指南

## 架构概述
这是一个 Monorepo 全栈应用：
- 后端：`/backend`
- 后端异步任务消费者: `/backend/consumer/main.py`
- 前端：`/frontend`

## 绝对红线 (Critical Rules)
1. 代码隔离：修改后端代码时,绝对禁止改动 `/frontend` 目录；修改前端时,绝对禁止改动 `/backend` 目录。
2. 每次修改后必须跑测试：对后端代码做了任何修改后,必须执行 `cd backend && .venv/bin/python3 -m pytest` 验证全部通过；对前端代码做了任何修改后,必须执行 `cd frontend && npx vitest run` 验证通过。如有失败,分析报告并修复后再提交。
3. 新增代码必须考虑测试：新增端点/service/repository 后,同步补充 pytest 集成测试或单元测试。新增前端模块后,同步补充 vitest 单元测试。
4. Spec开发：必须使用OpenSpec进行开发,命令如下：/opsx:propose、/opsx:apply、/opsx:archive、/opsx:explore。
5. 代码分析优先使用 CodeGraph MCP：进行以下任务时,第一步必须使用 CodeGraph MCP 工具（调用图/符号搜索/引用追踪等）：
   - 定位某个功能归属的服务或模块
   - 追踪函数调用链（谁调用了谁）
   - 查找函数/类定义及其所有引用位置
   - 修改代码前评估影响范围（哪些地方会被波及）
   仅当 CodeGraph 未覆盖具体细节时（如动态生成代码、配置文件字符串匹配、运行时注入逻辑）,才回退使用 `grep` / `read_file` 等传统搜索方式。
6. 绝对禁止在测试失败的情况下提交或报告完成。

## AI 测试自验证流程
修改代码后必须自动跑测试,失败后由前端或者后端开发修复后再跑,直到全部通过。
- 如果前端或者后端没有启动,自己启动前后端跑测试
- 测试过程中发现问题,将问题提给对应开发进行修复,全部修复完成输出一份测试报告

## 服务启动与测试命令速查

> 启动方式详见 `.vscode/launch.json`。后端 WEB 服务、消费者进程、前端均走 VS Code 调试配置;。

| 类别 | 位置 | 命令 | 说明 |
|------|------|------|------|
| 启动 | 后端 WEB | VS Code 调试配置 `FastAPI: app.main (debug)` | debugpy 附加,自动关闭 reload 保证断点生效 |
| 启动 | 消费者进程 | VS Code 调试配置 `FastStream: consumer (debug)` | FastStream 连 Redis 起消费循环,断点设在 `utils/consumer.py` |
| 启动 | 前端 | `nvm use v22.21.1` → `cd frontend && npx vite` | 或调试配置 `Vite: frontend dev`;Vite 6 要求 Node ≥18,固定 v22.21.1 |
| 测试 | 后端全量 | `cd backend && .venv/bin/python -m pytest` | 跑全部 76+ 测试 |
| 测试 | 后端全量+覆盖率 | `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` | 含覆盖率报告,阈值 70% |
| 测试 | 后端单文件 | `cd backend && .venv/bin/python -m pytest tests/integration/test_auth.py -v` | 指定文件 |
| 测试 | 后端单测试 | `cd backend && .venv/bin/python -m pytest tests/integration/test_auth.py::TestLogin::test_login_success -v` | 指定测试 |
| 测试 | 前端全量 | `cd frontend && npx vitest run` | 跑全部 12+ 测试 |
| 测试 | 前端覆盖率 | `cd frontend && npx vitest run --coverage` | 含覆盖率报告 |
| 测试 | 前端 E2E | 启动后端+前端+消费者,先写 Playwright spec,再 `cd frontend && npx playwright test`(headless) | 详见 tester skill |

## 全局环境变量
- 所有敏感配置（数据库连接、密钥）必须通过 `.env` 文件注入,严禁硬编码。

## AI 自我验证工作流
修改代码后必须按以下步骤操作：
1. 修改代码;
2. 对应开发跑单测,必须全部单测通过;
3. 不通过,由对应开发进行分析修复;
4. 通过后交给测试人员进行E2E场景测试;
5. 场景测试必须严格按照测试用例执行,
5. 第2、3、4循环执行直到全部问题修复后;
6. 测试人员按照测试用例进行E2E场景测试;
7. 全部测试输出测试报告,并提示用户进行归档;

---
*详细的后端开发规范请查阅 `backend/CLAUDE.md`*
*详细的前端开发规范请查阅 `frontend/CLAUDE.md`*

## Spec规范
1. 先明确需求背后的目的,不要盲目实现需求,明确后再决定怎么做;
2. 技术栈选型时至少罗列多个技术栈方案明确优缺点,选择开源项目时至少star数在5000以上;
3. Openspec文档应该放在本项目根目录下
4. 所有 openspec 命令都加 cd 项目根目录 && 前缀
