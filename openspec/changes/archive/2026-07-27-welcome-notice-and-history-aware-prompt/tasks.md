## 1. 后端：客服回复策略（customer-service-reply）

> 红线：本组仅改动 `/backend`，禁止触碰 `/frontend`。

- [x] 1.1 新建 `backend/app/agents/customer_service/prompts.py`，定义 `SYSTEM_PROMPT_BASE` 常量：内容取自 `example_sys_prompt.md`（角色/核心原则/回答规范/处理流程），并在末尾追加"对话上下文支持"补丁段（回忆与指代 / 澄清追问 / 身份能力三类放行 + 业务事实类仍严格执行无据转人工的边界声明）。**因前端 `answer` 为纯文本渲染、不做 Markdown 兜底，SHALL 保留并强化 example prompt 的"检索内容 MD→纯文本口语化"规范**（否则用户会直接看到原始 MD 符号）。**新文件须遵守后端 CLAUDE.md 约定**：带项目注释头（`@Project/@File/@Author/@Date/@Desc`）；若有函数须 Sphinx 文档串 + `typing` 命名类型注解（禁 `list/dict/tuple` 裸注解）+ f-format 字符串。
- [x] 1.2 重构 `backend/app/agents/customer_service/nodes.py` 的 `generate_node` 为三段分离：以 `SYSTEM_PROMPT_BASE` 为静态人设基础；检索命中时在其后**动态拼接**知识库段（`hybrid_search` 命中的 Q/A 列表）；**移除**当前 `if context / else` 中"未命中 → 强制转人工 prompt"的硬分支（未命中时不拼接知识库段，由 LLM 依补丁段规则自行判定）。system prompt 仍以 `HumanMessage` 承载并置于 `messages` 序列首位（沿用现状）。
- [x] 1.3 编写/更新 `generate_node` 单测（建议 `backend/tests/unit/test_customer_service_nodes.py`），**单测只验证 prompt 构造正确性**（LLM 真实输出行为不属单测范畴，靠 E2E）：(a) 命中时拼出的 prompt 含知识库段；(b) 未命中时 prompt **不含**"强制转人工/暂未收录"硬指令、不含知识库段；(c) prompt 含"对话上下文支持"补丁段；(d) prompt 含 MD→纯文本清洗指令；(e) 历史消息序列完整注入（含历史 Human/AI 对 + 当前问题）。LLM 用 fake 替身（不真实调用），`hybrid_search` 用 monkeypatch 分别返回命中/空。
- [x] 1.4 跑 `cd backend && ruff format . && ruff check .`，确保无错误警告；跑 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70`，全量通过且覆盖率达标。**不得新增失败**；既有失败项（knowledge/wecom 等）由「对齐到已知200」change 另案处理，不纳入本 change 验收。

## 2. 前端：欢迎语 SystemNotice 气泡（chat-system-notice）

> 红线：本组仅改动 `/frontend`，禁止触碰 `/backend`。

- [x] 2.1 （已确认）`answer` 为纯文本插值、前端不做 Markdown 渲染——故 MD 清洗职责归后端 prompt（见 1.1），前端无需兜底。本项为实现期备忘，apply 时直接勾选完成。
- [x] 2.2 在 `frontend/src/api/modules/conversation.ts` 新增 `SystemNotice` 类型：`{ kind: 'welcome' | 'system'; content: string; at: number }`，与 `MessagePair` 并列导出，`MessagePair` 契约保持不变。
- [x] 2.3 在 `ConversationTestView.vue` 新增 `notices = ref<SystemNotice[]>([])` 状态；改写 `onWelcome` 回调——移除 `message.info(welcome)`，改为：仅当 `messages.value.length === 0`（新建场景）时将 welcome 置入 `notices`（续聊场景抑制）；多次触发采用**覆盖**语义（`notices.value = [单条]`），不累加。
- [x] 2.4 在 `ConversationTestView.vue` 渲染模板：将 notices 作为**消息流首条**渲染于 `n-scrollbar` 内 `msg-list` 顶部、`messages` 之前，**随消息滚动**（非视口固定）；气泡复用现有 `msg-bubble--ai` 样式，**不含头像**（与现有 AI 回复气泡一致）。注意区分既有 `.welcome` 区块（`v-if="!authenticated"`，未认证时的欢迎**屏**）——那是另一回事，本任务不动它。
- [x] 2.5 编写 vitest 单测，覆盖：(a) 新建场景 `onWelcome` 将 welcome 置入 notices、不调用 `message.info`；(b) 续聊场景（messages 非空）welcome 被抑制；(c) `onWelcome` 多次触发采用覆盖语义不堆叠；(d) `SystemNotice` 不进入 `messages` 列表、不改变 `MessagePair` 契约。
- [x] 2.6 跑 `cd frontend && npx prettier --write . && npx eslint .`，确保无错误警告；跑 `cd frontend && npx vitest run`，全量通过。

## 3. 端到端验收与归档

- [x] 3.1 启动后端 WEB + 消费者进程 + 前端（见 `.vscode/launch.json` 调试配置），E2E 验证主路径（**LLM 真实行为在此验证，非单测**）：(a) 新建会话——欢迎语以**客服气泡**展示为消息流首条（非顶部 toast，也非未认证欢迎屏）；(b) 多轮记忆——先问"红冲是什么意思"，再问"我刚刚问了什么问题"，客服**回忆上文**作答（不报"暂未收录"）；(c) 业务盲区——问生僻术语，客服转人工；(d) MD 清洗——命中含 Markdown 的知识，客服输出纯文本（无 `**`/`-` 等符号）；(e) 续聊历史会话——不重复弹欢迎语。E2E 一律 headless，先写 Playwright spec 再执行。
- [x] 3.2 输出测试报告（覆盖后端单测 prompt 构造、前端单测、E2E 五条主路径），提示用户执行 `/opsx:archive welcome-notice-and-history-aware-prompt` 归档。
