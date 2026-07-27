## Why

`welcome-notice-and-history-aware-prompt` E2E 验收暴露:客服回答偶发暴露**原始 Markdown 加粗**(如 `**未提供具体的系统操作步骤**`)。前端 `answer` 字段采用纯文本插值渲染(不解析 Markdown),用户在气泡里看到字面 `**` 字符,破坏客服专业形象。

根因是 **prompt 约束的作用域漏洞**:当前 `SYSTEM_PROMPT_BASE` 的格式清洗规则主语是"检索内容若含有 Markdown 语法",只覆盖从知识库检索来的文本,**未覆盖 LLM 在自由发挥/兜底回答里自行生成的强调符号**。检索命中走"检索内容"路径时清洗有效,但 LLM 自由组织语言(澄清、转人工铺垫、部分命中补全)时产生的 `**加粗**` 完全落在规则之外。现在修因为这是用户可见瑕疵,且与"客服专业简洁"人设直接冲突。

## What Changes

- **强化格式清洗规则的作用域**:将 `SYSTEM_PROMPT_BASE` 格式清洗段的主语从"检索内容"扩展到"全部回复输出",明确禁止 LLM 自行生成任何 Markdown 符号(`**加粗**`、`*斜体*`、`# 标题`、`` `代码` ``、`- 列表`)。
- **评估确定性输出兜底清洗**(prompt 软约束的补强):对 LLM 最终输出剥离残留 Markdown 强调符号,作为"LLM 随机性导致 prompt 软约束偶发失效"的兜底保证。是否纳入本次范围、清洗规则的边界(只 strip 强调符号对、不误伤合法标点),在 design 拍板。
- **补充单测**:覆盖"自生成 Markdown 场景"的清洗验证,确保强化后 prompt/兜底逻辑可回归。

## Capabilities

### New Capabilities
<!-- 本次不引入新 capability,仅强化既有 customer-service-reply 的回复格式规范 -->
(无)

### Modified Capabilities
- `customer-service-reply`: 强化"回复格式与规范"requirement——格式清洗对象从"检索内容"扩展为"全部回复输出"(覆盖 LLM 自行生成的强调),并明确"输出不得含任何原始 Markdown 符号"。

## Impact

- **后端**:
  - `backend/app/agents/customer_service/prompts.py`(`SYSTEM_PROMPT_BASE` 格式清洗段措辞强化,作用域扩展)
  - `backend/app/agents/customer_service/nodes.py`(`generate_node` 输出兜底清洗,视 design 决策)
  - `backend/app/utils/` 或 `backend/app/agents/customer_service/`(新增 Markdown 清洗工具函数,视 design 决策)
  - `backend/tests/unit/`(补充清洗单测)
- **前端**:不涉及(`answer` 纯文本插值策略不变,清洗职责锁在后端)
- **API 契约**:不涉及(WebSocket 帧结构、`{code,msg,data}` 信封不变)
- **依赖**:不引入新依赖(后处理方案用标准库 `re` 即可)
