## Context

- **后端回复链路现状**：`call_agent`（`app/agents/runner.py:41-48`）已正确把历史 `[{question, answer}, ...]` 展开为 `[HumanMessage, AIMessage, ...]` 交替序列注入 graph 的 `state["messages"]`。**记忆数据是喂给 LLM 的**，问题不在历史链路。
- **真正的病灶**：`nodes.py:generate_node` 把"知识库检索未命中（`context` 为空）"无差别路由到 system prompt `"知识库未命中…请告知用户暂未收录…禁止编造"`，堵死了 LLM 利用对话历史回答回忆/指代/身份类问题的能力。同时人设 prompt 与知识库内容**混写**在 `if context / else` 两分支里，简短且缺失格式清洗、澄清、情绪升级、安全底线等规范。
- **前端展示现状**：`ConversationTestView.vue:84-86` 的 `onWelcome` 调 `message.info(welcome)`（Naive UI 全局 toast），欢迎语不在对话区、无客服气泡。后端 `chat_ws.py:_handle_auth` 无论新建/续聊都通过 auth 帧 `data.welcome` 返回欢迎语（协议层不变）。
- **资产**：`example_sys_prompt.md` 提供了完整客服人设规范（角色/原则/规范/流程/示例），可作为 `SYSTEM_PROMPT_BASE` 来源。
- **约束**：前后端代码隔离红线；WS 协议帧契约不变；`MessagePair` 字段契约不变；DB schema 不变；不改检索算法本身（`hybrid_search` 阈值调优属 Non-Goal）。

## Goals / Non-Goals

**Goals:**
- 客服能依据对话历史回答回忆/指代澄清/身份能力类问题，不再误报"暂未收录"。
- 业务事实类问题仍严格 RAG：知识库有据必答、无据转人工、禁止编造（保留 example prompt 铁律）。
- system prompt 重构为"人设 / 知识库 / 历史上下文补丁"三段分离，可独立单测、可维护。
- 欢迎语以客服气泡（`SystemNotice`）展示在对话区顶部，新建会话显示、续聊不重复弹。
- 顺带获得 example prompt 中当前缺失的格式清洗、模糊澄清、情绪升级、安全底线能力。

**Non-Goals:**
- 不引入独立意图分类节点/意图识别模型（曾考虑的"方案 B 意图分流"，否决——过度工程，意图误判会引入新 bug；改用 prompt 内分级）。
- 不改 WS 协议帧、不改 `MessagePair` 契约、不改 DB schema、不改 Redis Stream 拓扑。
- 不调 `hybrid_search` 检索阈值/权重（曾考虑的"方案 C"，留待后续独立 change）。
- 不做前端时间线合并渲染（B2），只做 B1 顶部固定。
- 欢迎语不持久化到 `messages_json`（纯前端内存态，靠 WS 重连重推）。

## Decisions

### D1. system prompt 三段分离，落点 `app/agents/customer_service/prompts.py`

`SYSTEM_PROMPT_BASE`（静态人设，取自 `example_sys_prompt.md`）+ 历史上下文补丁段（静态）合并为基础常量；知识库段在 `generate_node` 内于**命中时动态拼接**到基础常量之后。

- **落点选 `prompts.py` 常量**（非 `settings` 环境变量、非运行时读文件）：prompt 是 agent 内聚资产，且 `example_sys_prompt.md` 内容较长不适合环境变量；内联常量避免运行时文件依赖、便于单测与版本管理。`example_sys_prompt.md` 保留为"内容来源"文档。
- **备选（否决）**：保持当前单段 `if/else` 拼接——命中/未命中分支耦合，无法独立测试人设与知识库注入。

### D2. 历史上下文补丁段——prompt 内分级，而非独立意图节点

在 `SYSTEM_PROMPT_BASE` 末尾追加"对话上下文支持"段，明确三类**非编造**的对话型回答：回忆与指代、澄清追问、身份与能力；并显式声明"除以上三类外，业务事实类问题仍严格执行核心原则1（无据转人工、禁止推测）"。

- **理由**：最小改动直击根因；`call_agent` 已把历史喂给 LLM，只差 prompt 放权。把"基于对话历史的如实回顾"与"编造推测"在措辞上划清边界。
- **备选（否决）**：retrieve 前加意图分类节点跳过 RAG——更精准但新增节点+意图判定+误判风险，改动量大。

### D3. 检索未命中不再等价于"转人工"

`generate_node` 移除"未命中 → 强制转人工 prompt"的硬分支。无论命中与否，统一以 `SYSTEM_PROMPT_BASE`（含历史补丁）为人设；命中时追加知识库段，未命中时不追加。由 LLM 依据补丁段规则自行判断：业务盲区 → 转人工；回忆/澄清/身份 → 依据历史回答。

### D4. 欢迎语采用方案 B（独立 `SystemNotice`），渲染为消息流首条、随滚动、不带头像

新增 `SystemNotice` 类型（`{kind: 'welcome'|'system', content, at}`）与 `notices` 状态，与问答 `MessagePair` 解耦。`onWelcome` 替掉 `message.info` toast，改写为将欢迎语置入 `notices`。渲染上，notices 作为**消息流的第一条**渲染于 `n-scrollbar` 内 `msg-list` 顶部、`messages` 之前，**随消息正常滚动**（IM 体验：聊多了向下滚会滚走，回顶能看到）——而非视口固定始终占屏。气泡样式复用现有 `msg-bubble--ai`（**不含头像**，与现有 AI 回复气泡一致，现有 AI 气泡本就无头像）。

- **方案 B 优于 A**：避免"空 question"隐式契约污染 `MessagePair`；天然支持未来"转接通知/系统公告"扩展。
- **方案 B 优于 C**（独立 UI 块不入列表）：语义更清晰，且与消息列表共享气泡渲染逻辑。
- **消息流首条 优于 视口固定**：欢迎语本质是"客服发的第一条消息"，应随对话流动；视口固定会导致聊 20 条后仍占顶部一行，反 IM 直觉。SystemNotice 类型/状态仍独立（保留解耦优点），仅渲染位置在消息流内。
- **不带头像 优于 带头像**：现有 AI 回复气泡（`msg-bubble--ai`）无头像，notices 气泡与之保持一致；若带头像会引入"通知有头像、回复无头像"的视觉割裂，且超出本 change 范围。全场景头像统一应另起前端 change。

### D5. 续聊场景抑制欢迎语 + 多次触发覆盖

`onWelcome` 内判断 `messages.value.length === 0` 才置入 `notices`。续聊（历史已加载、`messages` 非空）时丢弃 welcome。WS 重连等导致 `onWelcome` 多次触发时，采用**覆盖**语义（`notices.value = [{...}]`），不累加，避免欢迎语堆叠。

- **理由**：后端 `_handle_auth` 无差别推 welcome（协议层不改，红线友好），由前端按场景抑制；续聊是回来接着聊，重复弹"欢迎光临"是打扰。
- **副作用**：续聊刷新页面后会重新走 WS 鉴权，因 `messages` 已从 `getMessages` 加载非空，welcome 被抑制——符合预期。

### D6. 沿用 HumanMessage 承载 system prompt

保持 `generate_node` 现状：system prompt 作为 `messages` 序列的**首条 HumanMessage**（注释说明部分 API 网关不支持 system role）。本变更不改承载方式，只改 prompt 内容与拼接逻辑。

## Risks / Trade-offs

- **[风险] prompt 放权后 LLM 在非业务问题上发散/废话** → 缓解：补丁段显式约束"业务事实类仍严格 RAG 无据转人工"；**单测锁定 prompt 构造正确性**（命中含知识库段、未命中不含强制转人工话术、含补丁段），LLM 真实行为（回忆/转人工）由 E2E 验证。
- **[已解决] example prompt 的"格式清洗 MD→纯文本"职责** → 前端 `answer` 纯文本渲染（见 Resolved Decisions），清洗完全归后端 prompt，无前端渲染冲突。
- **[风险] 与既有 `.welcome` 区块命名/语义混淆** → 缓解：`ConversationTestView.vue` 模板已有 `.welcome`（`v-if="!authenticated"`，未认证时的欢迎**屏**），与本 change 的 SystemNotice（auth 后 WELCOME_MESSAGE 的客服气泡）是两回事；D4 与 tasks 2.4 已显式区分，实现时不得混用。
- **[风险] `SYSTEM_PROMPT_BASE` 较长抬高每次调用 token 成本** → 缓解：静态前缀可命中 provider 端 prompt caching（若支持）；补丁段措辞精简。
- **[权衡] 欢迎语不持久化 → 翻历史会话看不到当初欢迎语** → 取舍接受：通常无需回看，且新建会话每次连接都会重推。
- **[权衡] 续聊抑制 welcome 纯靠前端内存判断** → 若未来后端想区分"新建/续聊推不同欢迎语"，需协议层扩展；当前不涉及。

## Migration Plan

- **后端独立推进**：新增 `prompts.py` → 重构 `generate_node` → 补/改单测 → `cd backend && .venv/bin/python3 -m pytest`。全程不动 `/frontend`。
- **前端独立推进**：`conversation.ts` 加 `SystemNotice` → `ConversationTestView.vue` 改 `onWelcome` + 渲染模板 → 补 vitest → `cd frontend && npx vitest run`。全程不动 `/backend`。
- **无耦合**：两 task 可并行或分序部署。后端先行可独立验证记忆修复效果；前端先行可独立验证气泡展示。
- **回滚**：后端回滚 `prompts.py` 与 `generate_node`；前端回滚 `onWelcome` 与渲染模板。两端互不影响。

## Resolved Decisions（原开放问题，已与用户确认）

1. **前端 `answer` 渲染方式 = 纯文本插值**（已确认）：`ConversationTestView.vue` 对 `answer` 做纯文本渲染，**不做 Markdown 渲染**。因此 example prompt"检索内容 MD→纯文本口语化"的清洗职责**完全归后端 LLM/prompt**，前端不兜底——`SYSTEM_PROMPT_BASE` SHALL 保留并强化 example prompt 的格式清洗规范：检索到的 Markdown 内容必须由 LLM 转换为纯文本后输出，否则用户将直接看到原始 MD 符号。后端单测 SHALL 覆盖"命中内容含 MD → 输出纯文本"场景。
2. **`SYSTEM_PROMPT_BASE` = 内联常量**（已确认）：本期保持 D1 决策，作为 `prompts.py` Python 常量，不做 settings 配置化。若后续运营要求不改代码即可调 prompt，另起 change 升级为 settings 字段或文件加载。
