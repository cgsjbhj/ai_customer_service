# 设计: 修复 webhook 机器人名剥离配置错配与 LLM 断上下文

## Context

- `MentionParser.parse`（`app/utils/mention_parser.py`）逻辑正确：群聊 + 非空 robot_name + 前缀匹配三条件。配置值错配是唯一根因；`WEBHOOK_ROBOT_CONFIG` 仅 `config.py:222` 默认值一处实际生效（.env.example 为 `{}`，.env/.env.development/.env.production/k8s 均无该键）。
- `call_agent`（`app/agents/runner.py:17`）的记忆完全由 `history` 参数逐对转 Human/AIMessage 构成，无独立持久记忆；webhook 载荷无 history 字段。protobuf 路径 `AgentTaskConsumer.process_message` 已有正确范式：先加载会话构建 history 再调 agent。

## Goals / Non-Goals

**Goals**
- 配置 robot_name 与有机云实际机器人名「麦闪闪2」一致，@剥离恢复生效。
- webhook 路径 call_agent 携带同会话已回答问答对，600s 窗口内上下文连续。

**Non-Goals**
- 不改 @剥离的匹配算法与 spec 契约（`robot-mention-parse` / `send-message-webhook` 需求不变）。
- 不给 history 设条数/token 上限（与 protobuf 路径行为对齐；会话超长裁剪属独立议题）。
- 不将 history 构建下沉为共享 helper（两处重复尚可容忍，出现第三处再抽象）。

## Decisions

### Decision 1: 直接修正 config.py 默认值

`robot_name: "客服小助手"` → `"麦闪闪2"`。无任何部署面需要同步（唯一生效来源即该默认值）；`.env.example` 保持 `{}` 占位不动。

### Decision 2: history 读取用无锁 SELECT（MUST NOT 复用 with_for_update 版本）

`_load_history` 以普通 SELECT（session_id + is_deleted=0）读 messages_json 构建 history。若用行锁版本，锁将在 LLM 调用（数秒）期间持有，阻塞同群并发消息的落库——直接破坏 `extend-webhook-session-ttl` 评审整改建立的并发写入安全。读到稍旧快照（并发追加未提交）对上下文构建无害。

### Decision 3: history 项结构与 AgentTaskConsumer 同构

每项 `{"question": q, "answer": a}`，仅收 answer 非空的问答对（未回答项/占位项不构成有效上下文）。会话不存在返回空列表。

## Risks / Trade-offs

- **[配置漂移]** 未来新增机器人若 robot_name 再错配，症状同本缺陷。→ 缓解：`WebhookConfig._validate_robot_names` 已有互为前缀校验；错配属环境数据问题，靠发布检查。
- **[history 无上限]** 600s 活跃群会话理论上可累积大量问答对，token 成本随之上限不明。→ 与既有 protobuf 路径一致，接受；超长裁剪独立评估。
- **[旧数据无上下文]** 历史已裂开的会话互不连续（各自首条无前文）。→ 预期行为，新会话起连续。
