## MODIFIED Requirements

### Requirement: 回复格式与规范
系统 SHALL 遵循 `SYSTEM_PROMPT_BASE` 定义的回答规范:中文、专业简洁友好;涉及多步骤操作时用阿拉伯数字(`1. 2. 3.`)清晰列出。**全部回复输出 SHALL NOT 含任何原始 Markdown 符号**——无论内容来自检索知识库还是 LLM 自行组织,均不得出现 `**加粗**`、`*斜体*`、`# 标题`、`` `代码` ``、`- 列表` 等 Markdown 标记;需要强调时 SHALL 使用纯文字(如"重点注意:")而非加粗或斜体。该格式清洗约束 SHALL 承载于 `app/agents/customer_service/prompts.py` 的 `SYSTEM_PROMPT_BASE` 常量。

#### Scenario: 检索内容含 Markdown 转纯文本
- **WHEN** 命中的知识库内容含有 Markdown 语法标记
- **THEN** 客服输出转换为口语化纯文本的答案,不直接暴露原始 Markdown

#### Scenario: LLM 自生成 Markdown 被抑制
- **WHEN** LLM 在自由发挥路径(澄清反问、转人工铺垫、部分命中补全、回忆上文)组织回复,且未直接引用检索内容
- **THEN** 客服输出 SHALL NOT 含 LLM 自行生成的 `**加粗**`、`*斜体*`、`# 标题`、`` `代码` ``、`- 列表` 等 Markdown 标记,需要强调时使用纯文字

#### Scenario: 强调用纯文字替代 Markdown
- **WHEN** 客服需要在回复中对某一要点进行强调
- **THEN** 客服 SHALL 使用纯文字表述(如"重点注意:"、"特别提醒:"),SHALL NOT 使用 `**加粗**` 或 `*斜体*` 等 Markdown 强调符号

#### Scenario: 安全底线护栏
- **WHEN** 用户主动提供密码、验证码、身份证等敏感信息,或要求客服索要此类信息
- **THEN** 客服提醒用户勿泄露并引导至官方渠道
