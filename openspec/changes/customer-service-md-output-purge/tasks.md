# Implementation Tasks

## 1. 后端 prompt 强化

- [ ] 1.1 [backend] 强化 `app/agents/customer_service/prompts.py` 的 `SYSTEM_PROMPT_BASE` 格式清洗段:主语从"检索内容"扩展为"全部回复输出严禁任何 Markdown 符号";显式枚举禁止符号(`**加粗**`、`*斜体*`、`# 标题`、`` `代码` ``、`- 列表`);并给出合规替代——"需要强调时用纯文字(如'重点注意:')而非加粗或斜体"(依赖:无)
- [ ] 1.2 [backend] 新增 `tests/unit/test_prompts.py`,断言 `SYSTEM_PROMPT_BASE` 含"全部回复输出严禁任何 Markdown 符号"字样(作用域扩展落地),且 5 类禁止符号(`**`、`*`、`#`、`` ` ``、`- `)在规则文本中被显式枚举(契约守卫,防回退)(依赖:1.1)

## 2. 静态检查与回归

- [ ] 2.1 [backend] 运行 `cd backend && .venv/bin/python3 -m ruff format app/ tests/ && .venv/bin/python3 -m ruff check app/ tests/`,确保无错误无警告(依赖:1.2)
- [ ] 2.2 [backend] 运行 `cd backend && .venv/bin/python3 -m pytest`,确保全量通过且覆盖率 ≥70%(依赖:2.1)

## 3. E2E 验证(自生成 MD 抑制)

- [ ] 3.1 [test] 启动后端 WEB + 消费者进程,复跑 `backend/scripts/_e2e_verify_fix.py` 多轮对话(红冲 → 我刚刚问了什么问题),并经 `ConversationTestView` 真实页面随机抽测 3-5 轮自由发挥问句(澄清/转人工铺垫/部分命中补全),确认客服回复无 `**加粗**`、`*斜体*`、`# 标题`、`` `代码` ``、`- 列表` 等 Markdown 符号暴露(依赖:2.2)
