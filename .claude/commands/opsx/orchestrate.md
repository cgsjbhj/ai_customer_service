---
name: "OPSX: Orchestrate"
description: Implement tasks IN PARALLEL by dispatching to subagent skills (backend-dev / frontend-dev / code-review / tester)
category: Workflow
tags: [workflow, artifacts, experimental, parallel]
---

# OPSX: Orchestrate — 并行编排执行器

**核心能力**：读取 OpenSpec change 的 `tasks.md`，解析依赖树，将无依赖的任务**并行分派**给对应的子智能体（backend-dev / frontend-dev / code-review / tester），逐批次推进直到全部完成。

**完整管道**：

```
实现（并行） → 代码审查 → 审查通过？→ 是 → 测试 → 归档
                  ↓ 否
              打回修复 → 重新审查
```

---

## 流程概览

```
/opsx:orchestrate

  1. 选择 change
  2. 读取 tasks.md，解析依赖树
  3. 构建并行批次（同批次无依赖的任务可以并行）
  4. 逐批次实现：
     ┌─ 批次内任务 → 按 scope 分派给 backend-dev / frontend-dev ← 并行
     └─ 等待全部完成 → 运行 tester 验证
  5. 代码审查（全部实现完成后）：
     ┌─ code-review 子智能体审查所有变更
     └─ CHANGES_REQUESTED？→ 打回对应开发修复 → 重新审查
  6. 测试验证（审查通过后）：
     ┌─ tester 阶段一：接口测试（真实 HTTP）
     ├─ 不通过？→ 打回开发修复（跳过审查直接修）
     └─ tester 阶段二：场景测试（E2E）
  7. 全部完成 → 提示 /opsx:archive
```

---

## 步骤 1：选择 Change

与 `/opsx:apply` 完全相同：

- 如果用户指定了 change 名称，直接使用
- 否则从对话上下文推断
- 如果模糊或存在多个活跃 change，调用 `ask` 工具让用户选择

## 步骤 2：获取 Change 信息

```bash
openspec status --change "<change-name>" --json
openspec instructions apply --change "<change-name>" --json
```

读取 `contextFiles` 中列出的所有文件（特别是 `tasks.md`）。

## 步骤 3：解析 tasks.md 构建依赖树

### 3.1 提取任务

从 `tasks.md` 中提取所有 `- [ ]` 未完成任务，按以下规则解析：

**任务格式规范**（须在 propose 阶段遵守）：

```
- [ ] <编号> <标题>（依赖：<前置编号1>, <前置编号2>）
- [ ] <编号> <标题>（依赖：无）   ← 无依赖
- [ ] <编号> <标题>              ← 省略 = 继承阶段隐式依赖
```

**scope 推断规则**（确定由哪个子智能体执行）：

| 任务特征 | scope | 分派给 |
|----------|-------|--------|
| 涉及 `backend/` 或 `scheduler/` 目录 | `backend` | `backend-dev` skill |
| 涉及 `frontend/` 目录 | `frontend` | `frontend-dev` skill |
| 涉及 `tests/` 目录 | `test` | `tester` skill |
| 无法确定或涉及两者 | `mixed` | 当前智能体内联执行 |

**scope 推断方法**：根据任务标题/描述中的关键词判断。例如：
- "实现 `app/...`"、"后端 endpoint"、"`backend/`"、"Repository" → `backend`
- "实现 `src/...`"、"前端页面"、"`frontend/`"、"Vue 组件" → `frontend`
- "编写 `tests/...`"、"测试"、"编写测试" → `test`
- 含 "Test" 关键字且在阶段名称带"测试"的阶段中 → `test`

### 3.2 构建依赖图

1. 如果有显式 `（依赖：xx）` 标注，使用它
2. 如果没有标注，则按**阶段编号**推断隐式依赖：
   - 同一阶段的任务：编号小的先于编号大的（如 2.1 先于 2.2）
   - 不同阶段的任务：前一阶段的所有任务都是后一阶段的前置依赖
3. 如果没有阶段分组，则按编号顺序依次依赖

输出一个依赖列表，例如：

```json
[
  {"id": "1.1", "desc": "...", "scope": "backend", "deps": []},
  {"id": "1.2", "desc": "...", "scope": "backend", "deps": ["1.1"]},
  {"id": "2.1", "desc": "...", "scope": "frontend", "deps": []},
  {"id": "2.2", "desc": "...", "scope": "frontend", "deps": ["2.1"]},
  {"id": "3.1", "desc": "...", "scope": "backend", "deps": ["1.2"]},
]
```

### 3.3 生成并行批次

算法：
```
未完成任务 = 全部 pending 任务
批次 = []

while 未完成任务不为空:
    当前批次 = { t in 未完成任务 | t.deps 全部已满足 }
    如果当前批次为空:
        报告死锁，列出阻塞的任务及其未满足的依赖
        退出
    批次.append(当前批次)
    从未完成任务移除当前批次

输出: 批次[0], 批次[1], ...
```

每个批次内的任务互相没有依赖关系，可以并行执行。

## 步骤 4：逐批次实现

### 批次执行循环

对每个批次：

```
## 批次 N：<任务列表>
```

### 4.1 按 scope 分派

对于批次中的每个任务，按 scope 分派：

| scope | 分派方式 |
|-------|---------|
| `backend` | 用 `task(run_in_background=true)` 调用 `backend-dev` skill |
| `frontend` | 用 `task(run_in_background=true)` 调用 `frontend-dev` skill |
| `test` | 用 `task(run_in_background=true)` 调用 `tester` skill |
| `mixed` | 当前智能体内联执行（不使用 run_in_background） |

**分派 prompt 模板**：

```
backend-dev: 请实现以下任务：
  - 任务编号：<编号>
  - 任务描述：<原任务标题>
  - 参考文件：<tasks.md 中提到的文件路径>
  - 约束：只修改 backend/ 目录，禁止修改 frontend/
  - 完成后必须运行：ruff check 和 pytest

frontend-dev: 请实现以下任务：
  - 任务编号：<编号>
  - 任务描述：<原任务标题>
  - 参考文件：<tasks.md 中提到的文件路径>
  - 约束：只修改 frontend/ 目录，禁止修改 backend/
  - 完成后必须运行：npx vitest run

tester: 请验证以下任务：
  - 任务编号：<编号>
  - 任务描述：<原任务标题>
  - 验证范围：<要测试的接口/组件>
  - 约束：只执行测试，不修改实现代码
  - 完成后报告测试结果
```

### 4.2 并行启动

```python
# 伪代码
subagent_jobs = []
for task in batch:
    if task.scope == "backend":
        job = task(run_in_background=true, prompt=build_backend_prompt(task))
    elif task.scope == "frontend":
        job = task(run_in_background=true, prompt=build_frontend_prompt(task))
    elif task.scope == "test":
        job = task(run_in_background=true, prompt=build_tester_prompt(task))
    else:
        内联执行
    subagent_jobs.append(job)

# 等待本批次所有子智能体完成
results = wait(subagent_jobs)
```

### 4.3 验证批次

本批次所有任务完成后，运行基础验证：

```bash
# 如果本批次包含 backend 任务
cd /Users/jiso/Documents/guanmai_code/GMCustomerService/backend
.venv/bin/python3 -m pytest --ignore=tests/integration/test_knowledge.py -x -q

# 如果本批次包含 frontend 任务
export PATH="/Users/jiso/.nvm/versions/node/v22.21.1/bin:$PATH"
cd /Users/jiso/Documents/guanmai_code/GMCustomerService/frontend
npx vitest run
```

如果验证失败：
- 分析失败原因
- 打回对应子智能体修复（重新启动子 agent 来修复）
- 修复后重新验证

### 4.4 更新 tasks.md

在 `tasks.md` 中将已完成的任务从 `- [ ]` 标记为 `- [x]`

### 4.5 进入下一批次

继续步骤 4 直到所有批次完成。

## 步骤 5：代码审查

### 5.1 触发条件

所有实现批次（步骤 4）全部完成后，自动进入代码审查阶段。

### 5.2 启动审查

用 `task(run_in_background=true)` 调用 `code-review` skill：

```
code-review: 请审查以下变更的全部代码

  - 变更名称：<change-name>
  - 变更范围：
    <列出所有实现批次涉及的文件和改动要点>
  - 审查重点：
    - 代码质量和规范合规性（参考项目的 CLAUDE.md 规范）
    - 安全性（输入校验、权限控制）
    - 与现有架构的一致性
    - 测试覆盖是否充分

  - 约束：只审查不修改代码
  - 输出：APPROVED 或 CHANGES_REQUESTED（含具体修改建议）
```

### 5.3 处理审查结果

| 审查结果 | 处理方式 |
|----------|---------|
| `APPROVED` | 进入步骤 6（测试验证） |
| `CHANGES_REQUESTED` | 按审查意见分派给对应子智能体修复，重新审查 |

**修复循环**：

```
CHANGES_REQUESTED

  ├─ 只涉及 backend？→ backend-dev 子智能体修复 ← 可并行
  ├─ 只涉及 frontend？→ frontend-dev 子智能体修复
  ├─ 两者都有 → 两个并行修复
  └─ 修复完成后 → 重新启动 code-review 子智能体审查

  → 直到 APPROVED
```

### 5.4 修复 prompt 模板

```
backend-dev/frontend-dev: 请修复以下代码审查意见

  - 变更名称：<change-name>
  - 审查意见：
    <code-review 输出的修改建议列表>
  - 约束：只修改审查意见中指出的文件
  - 完成后必须运行对应测试确保不破坏已有功能
```

## 步骤 6：测试验证

### 6.1 触发条件

代码审查（步骤 5）结果为 `APPROVED` 后，进入测试验证阶段。

### 6.2 阶段一：接口测试（Interface Testing）

**目标**：在真实 HTTP 环境下验证所有后端接口的通信正常，响应结构符合契约。

用 `task(run_in_background=true)` 调用 `tester` skill：

```
tester: 执行接口测试（阶段一）

  - 变更名称：<change-name>
  - 涉及的后端端点：<列出本次变更涉及的所有 API 端点>
  - 执行步骤：
    1. 确保后端服务已启动（http://localhost:8000）
    2. 使用 httpx 对本次变更涉及的所有端点发送真实 HTTP 请求
    3. 验证端点返回正确的 {code, msg, data} 结构
    4. 验证认证/授权机制
    5. 验证异常路径（参数缺失、权限不足、资源不存在）
    6. 确认无 5xx 错误、无超时、无数据库异常

  - 约束：只执行测试不修改代码
  - 输出：测试报告（通过/失败/失败详情）

  - 通过标准：
    ✅ 所有接口返回 code === 0（成功）或正确的业务错误码
    ✅ 无 5xx 服务端错误、无连接超时
```

**失败处理**：
```
接口测试不通过
  → 分析失败根因
  → 打回对应开发修复（直接修复，跳过审查）
  → 重新执行阶段一
  → 直到阶段一全部通过
```

### 6.3 阶段二：场景测试（Scenario Testing）

**前提条件**：阶段一（接口测试）必须全部通过。

用 `task(run_in_background=true)` 调用 `tester` skill：

```
tester: 执行场景测试（阶段二）

  - 变更名称：<change-name>
  - 涉及的页面/流程：<列出本次变更涉及的前端页面和用户流程>
  - 执行步骤：
    1. 设计用户核心流程的 E2E 测试用例
    2. 覆盖正向流程（happy path）和异常流程
    3. 使用 playwright-mcp MCP 工具执行浏览器自动化测试：
       - browser_navigate：导航到目标页面
       - browser_snapshot：验证页面渲染状态
       - browser_click / browser_type：模拟用户交互
       - 截图记录关键步骤
    4. 记录测试结果，报告通过/失败详情

  - 约束：
    - 只执行测试不修改代码
    - 必须使用 playwright-mcp 提供的 MCP 工具（browser_navigate / browser_snapshot / browser_click / browser_type 等）执行 E2E 浏览器自动化测试，不得使用 npx playwright test CLI
  - 输出：测试报告（通过/失败/失败详情）

  - 通过标准：
    ✅ playwright-mcp E2E 测试全部通过
    ✅ 核心用户流程无断裂
```

**失败处理**：
```
场景测试不通过
  → 分析是前端问题还是后端问题
  → 分别打回对应开发修复（跳过审查直接修）
  → 重新执行阶段二
```

### 6.4 最终回归

两阶段测试全部通过后，运行最终回归：

```bash
# 后端全量
cd /Users/jiso/Documents/guanmai_code/GMCustomerService/backend
.venv/bin/python3 -m pytest --ignore=tests/integration/test_knowledge.py -x -q

# 前端全量
export PATH="/Users/jiso/.nvm/versions/node/v22.21.1/bin:$PATH"
cd /Users/jiso/Documents/guanmai_code/GMCustomerService/frontend
npx vitest run

# ruff 格式化+检查（如有后端改动）
cd /Users/jiso/Documents/guanmai_code/GMCustomerService/backend
.venv/bin/python3 -m ruff format app/ tests/
.venv/bin/python3 -m ruff check app/ tests/
```

## 步骤 7：归档

### 7.1 更新 tasks.md

将 `tasks.md` 中全部未完成任务标记为 `[x]`

### 7.2 输出完成报告

```
## Orchestrate Complete

**Change:** <change-name>
**Batches executed:** N
**Total tasks:** M
**Code Review:** APPROVED
**Tests:**
  - 阶段一（接口测试）：全部通过
  - 阶段二（场景测试）：全部通过
  - Backend pytest: N passed
  - Frontend vitest: N passed

All pipeline gates passed! Archive with `/opsx:archive`.
```

### 7.3 提示归档

提示用户 `/opsx:archive` 归档。

---

## 完整管道图

```
/opsx:orchestrate

  ┌─ 步骤 1-3：选择 change + 解析 tasks.md
  │
  ├─ 步骤 4：逐批次实现（可并行）
  │   ┌────────────────────────────────────────────┐
  │   │ 批次 1: 任务 A (backend) + 任务 B (frontend)│ ← 并行
  │   │ 批次 2: 任务 C (backend)                   │
  │   │ 批次 3: 任务 D (test)                      │
  │   └────────────────────────────────────────────┘
  │
  ├─ 步骤 5：代码审查
  │   ┌──────────────────────┐
  │   │ code-review 审查全部  │
  │   │      ↓               │
  │   │ CHANGES_REQUESTED?──→│ 打回修复 → 重新审查
  │   │ APPROVED             │
  │   └──────┬───────────────┘
  │          ↓
  ├─ 步骤 6：测试验证
  │   ┌──────────────────────┐
  │   │ 阶段一：接口测试      │
  │   │ 不通过？→ 打回修复    │
  │   │ 通过                 │
  │   │      ↓               │
  │   │ 阶段二：场景测试/E2E  │
  │   │ 不通过？→ 打回修复    │
  │   │ 通过                 │
  │   └──────┬───────────────┘
  │          ↓
  └─ 步骤 7：归档
       ┌──────────────────────┐
       │ 更新 tasks.md        │
       │ 输出完成报告          │
       │ 提示 /opsx:archive   │
       └──────────────────────┘
```

---

## Guardrails

- **依赖分析必须仔细**：搞错依赖关系会导致并行执行出现竞态条件
- **每个并行任务必须独立**：同批次的不同任务不能修改同一个文件
- **scope 必须准确**：backend 任务发给 frontend-dev 会产生红线违规
- **批次内所有任务完成后才进入下一批**：不要提前推进
- **代码审查是硬门禁**：审查不通过（CHANGES_REQUESTED）不得进入测试阶段
- **测试两阶段不可跳过**：阶段一未全部通过，禁止进入阶段二
- **验证失败必须修复后再推进**：不积累技术债务
- **每个子智能体的 prompt 必须清晰**：包含任务编号、具体描述、参考文件路径
- **如果死锁（所有剩余任务都有未满足依赖）**：报告给用户并等待指示

## 与现有 /opsx:apply 的关系

| 命令 | 执行方式 | 适用场景 |
|------|---------|----------|
| `/opsx:apply` | 顺序执行（单智能体） | 任务少、依赖链长、探索性实现 |
| `/opsx:orchestrate` | 并行编排（多智能体 + 审查 + 测试门禁） | 任务多且有无依赖的同层任务 |

两个命令互补，可以根据任务特点选择使用。
