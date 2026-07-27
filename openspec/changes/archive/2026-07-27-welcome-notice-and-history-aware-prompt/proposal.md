## Why

当前客服对话存在两个独立的体验缺陷，用户已实测复现：

1. **欢迎语展示错位**：欢迎语通过 Naive UI 全局 toast（`message.info`）展示，几秒后消失，不在对话区、无客服头像气泡——用户感知不到"客服在说话"，与"客服视角气泡"的预期不符。
2. **多轮记忆被误判为"暂未收录"**：用户先问"红冲是什么意思"得到解答，再问"我刚刚问了什么问题"，客服却回答"暂未收录该问题，建议联系人工客服"。根因不在对话历史链路（`call_agent` 已正确把历史展开为 `HumanMessage/AIMessage` 交替序列喂给 LLM），而在 `nodes.py:generate_node` 的 system prompt 分支——它把"知识库检索未命中"无差别路由到"暂未收录，转人工"，堵死了 LLM 利用对话历史回答回忆/指代/身份类问题的能力。

## What Changes

**后端（客服回复策略）：**
- 采用 `example_sys_prompt.md` 作为 `SYSTEM_PROMPT_BASE`（角色/原则/规范/流程，静态化入配置），替换 `nodes.py` 当前硬编码的两段简短 prompt。
- 知识库 context 改为**命中时动态拼接**到人设之后（当前是把人设和知识库混写）。
- 新增**"对话上下文支持"补丁段**：明确回忆/指代澄清/身份能力三类问题允许 LLM 依据对话历史回答，不视为"编造"，也不报"暂未收录"；其余业务事实类问题仍严格执行"知识库无据 → 转人工"。
- 重构 `generate_node`：人设 / 知识库 / 历史上下文补丁 **三段分离**，便于维护与单测。
- 顺带获得 example prompt 中当前缺失的能力：格式清洗（MD→纯文本口语化）、模糊问题先澄清、情绪升级转资深专员、敏感信息（密码/验证码）安全底线。

**前端（欢迎语展示）：**
- 新增 `SystemNotice` 类型与 `notices` 状态，与问答 `MessagePair` 解耦（方案 B）。
- `onWelcome` 回调改写：替掉 `message.info(welcome)` toast，改为将欢迎语置入 `notices`。
- 欢迎语以**客服气泡**形式渲染（复用客服头像），采用 **B1 顶部固定**渲染（非时间线合并）。
- **续聊场景（`messages` 非空）不显示欢迎语**，仅新建会话显示，避免老会话每次重连重复弹欢迎。

## Capabilities

### New Capabilities

- `customer-service-reply`: 客服回复生成策略——system prompt 人设（取自 example_sys_prompt）、知识库检索结果分级注入、对话历史上下文支持（回忆/指代澄清/身份三类放行，业务事实类仍严格 RAG）。
- `chat-system-notice`: 对话区系统通知展示——欢迎语作为客服单向气泡（`SystemNotice`），新建会话顶部固定展示，续聊不重复弹出；预留 `welcome`/`system` 多类型扩展。

### Modified Capabilities

无。`conversation-websocket` 的协议契约（auth 帧 `data.welcome` 字段、reply 帧 `MessagePair` 字段）保持不变，本变更只动展示侧与 agent 回复策略侧。

## Impact

- **后端代码**：`app/agents/customer_service/nodes.py`（`generate_node` 三段重构）；新增 system prompt 常量/配置承载 `example_sys_prompt.md` 内容（落点见 design）。
- **前端代码**：`src/views/conversations/ConversationTestView.vue`（`onWelcome` 改写 + 渲染模板增加 notices 区块）、`src/api/modules/conversation.ts`（新增 `SystemNotice` 类型）。
- **测试**：后端新增/更新 `generate_node` 单测（记忆类问题不报暂未收录、检索命中严格按知识库、检索未命中分级路由）；前端新增 `SystemNotice` 渲染与续聊抑制单测。
- **不变项**：WS 协议帧契约、`MessagePair` 字段契约、数据库 schema、Redis Stream 拓扑均不变。
- **红线遵守**：后端 task 与前端 task 相互隔离，互不跨目录改动。
