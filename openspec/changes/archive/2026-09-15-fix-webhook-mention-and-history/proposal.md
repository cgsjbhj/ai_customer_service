# 变更: 修复 webhook 机器人名剥离配置错配与 LLM 断上下文

## Why

生产实测暴露两个缺陷：

1. **@机器人名未剥离**：群消息 `@麦闪闪2 红冲是什么?` 原样进入 LLM 与落库。根因是配置值错配——`config.py` 的 `WEBHOOK_ROBOT_CONFIG` 默认值（所有环境实际生效的唯一来源，k8s/env 均无覆盖）写的是 `robot_name: "客服小助手"`，而有机云群内实际机器人名为「麦闪闪2」，`MentionParser` 前缀匹配永假。
2. **LLM 断上下文**：追问"我刚刚问了什么问题"被答"这是您首次发言"。`call_agent` 的对话记忆完全由 `history` 参数构成，但 webhook 载荷无 history 字段、消费者 `task.get("history", [])` 恒空——每条消息都当首条回答。90s TTL 时代会话频繁裂开掩盖了该缺陷，`extend-webhook-session-ttl` 把会话续到 600s 后升级为用户可感知（同会话 seq=2 无 seq=1 记忆）。

## What Changes

- `WEBHOOK_ROBOT_CONFIG` 默认值 `robot_name` 由「客服小助手」改为「麦闪闪2」（与有机云实际机器人名一致；剥离行为契约不变，仅修正配置值）。
- `WebhookAgentConsumer` 在调用 `call_agent` 前，以**无锁读**加载同 session_id 会话，从 `messages_json` 构建已回答的问答对作为 history 传入（对齐 protobuf 路径 `AgentTaskConsumer` 的既有范式），使 600s 会话窗口内连续追问具备上下文。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `webhook-agent-consumer`: 「消费 Webhook 任务」需求变更——调用 `call_agent` 前 SHALL 加载既有会话历史构建上下文（无历史则为空列表），LLM 回复具备同会话连续性。

## Impact

- `backend/app/core/config.py`: 默认配置 robot_name 值修正。
- `backend/consumer/webhook_agent_consumer.py`: 新增 `_load_history`（无锁 SELECT + messages_json → history），`process_message` 传 history 给 call_agent。
- 测试：`tests/unit/test_webhook_agent_consumer.py`（history 构建与传递断言）、`tests/integration/test_webhook_api.py`（@剥离用例机器人名同步为麦闪闪2）。
