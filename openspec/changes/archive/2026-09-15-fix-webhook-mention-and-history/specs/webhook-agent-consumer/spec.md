## MODIFIED Requirements

### Requirement: 消费 Webhook 任务
`WebhookAgentConsumer` SHALL 从 `webhook_task_stream` 消费 JSON 格式的 webhook 任务。解包后 SHALL 加载同 session_id 既有会话的已回答问答对构建 history（无锁读、不阻塞并发写入；会话不存在时 history 为空列表），再调用 `call_agent()` 生成 LLM 回复——同会话内连续追问 SHALL 具备上下文连续性。

#### Scenario: 消费文本消息任务
- **WHEN** 消费者从 `webhook_task_stream` 消费到文本消息任务
- **THEN** 解包 JSON 获取 session_id、agent_id、user_id、content 等字段
- **AND** 调用 `call_agent(agent_id, session_id, user_id, history, content)` 生成回复

#### Scenario: 既有会话携带上下文
- **WHEN** 会话已有包含回答的历史问答对，消费者处理该会话的下一条消息
- **THEN** `call_agent` 收到的 history 包含全部已回答问答对（question/answer）
- **AND** LLM 回复能感知本轮之前的提问与回答

#### Scenario: 新会话无上下文
- **WHEN** session_id 对应会话尚不存在（或历史问答对均无回答）
- **THEN** 传给 `call_agent` 的 history 为空列表，回复仅基于当前提问
