## 1. 数据层：user_id 改 String 并存 conversation_id

- [x] 1.1 `app/models/conversation.py`：`user_id` 列 `Integer` → `String(64)`，注释更新双语义（webhook=外部会话 ID 原值 / JWT=str(users.id)）
- [x] 1.2 新增 Alembic migration（down_revision=1ff983e4e1d3）：`ALTER COLUMN user_id TYPE VARCHAR(64) USING user_id::text`，downgrade 标注受限（仅空表/纯数字数据可回退）
- [x] 1.3 本地库 `alembic upgrade head` 验证通过

## 2. 写入与查询侧 str 适配

- [x] 2.1 `app/api/endpoints/conversations.py` JWT 创建：`user_id=str(current.id)`（:183）
- [x] 2.2 `app/api/endpoints/conversations.py` 查询：`list_conversations`(:122) 与 `_get_user_conv`(:404) 比较值改 `str(user_id)`
- [x] 2.3 `app/repositories/conversation.py`：`create/append_message` 签名 `user_id: str` + 查询比较 str（payload 校验保持 int，落库转 str 由调用方/仓储明确）
- [x] 2.4 `consumer/agent_task_consumer.py` `_get_conversation`：查询比较 `str(task.user_id)`（protobuf 契约不动）
- [x] 2.5 `consumer/conversation_persistence_consumer.py`：落库前 `str(task["user_id"])`（unpack 校验保持 int>0 不变）
- [x] 2.6 grep 复核：全库 `Conversation.user_id` 比较点与写入点已全部 str 化，无遗漏
- [x] 2.7 `app/api/endpoints/chat_ws.py`：`_resolve_resume` 与 `_handle_auth` 续聊归属校验的比较值改 `str(user_id)`；第2条建壳 `create_with_messages` 调用传 `str(state["user_id"])`（评审 C1：该链路原无测试覆盖，PG 下 varchar=int 比较直接报错）

## 3. 消费者：回声丢弃 + 换序 + 异常收敛

- [x] 3.1 `consumer/webhook_agent_consumer.py`：`process_message` 解包后对 `message_id.startswith("gm-")` 记 warning 并直接 return（清存量回声）
- [x] 3.2 换序：robotKey 解析前置（fail-fast，配置缺失记日志后 PermanentConsumerError DROP，不调 LLM，评审 S1）→ call_agent → `_write_conversation` → `send_message`，日志文案随顺序更新
- [x] 3.3 `_write_conversation` 落库值改用 `task["conversation_id"]`（不再接收/使用 senderId 作 user_id），内联 `import time` 改用 `_now_ms()`
- [x] 3.4 落库段与回发段异常归类 `PermanentConsumerError`（回发段先捕获 httpx 异常收敛），全路径零 RETRY

## 4. API 入口：回声拒收

- [x] 4.1 `app/api/endpoints/conversations.py` `_send_message_webhook`：加 `(req.messageId or "").startswith("gm-")` 判断 → warning + `return success(_empty_pair())`（审查 W1 后置于函数最前、IP 白名单之前）

## 5. Stream 生命周期（maxlen + XDEL）

- [x] 5.1 `utils/producer.py`：`publish_task/publish_json` 传 `maxlen=50000`（实现期验证 FastStream publish 参数；不可用则降级周期 XTRIM 并记录于 PR）
- [x] 5.2 `consumer/redis_streams_adapter.py`：`decode_raw_message` 返回 `(body, message_id)`，`handle_message` 解构；SUCCESS/DROP 后 `XDEL`（复用 `broker._connection`），RETRY 保留
- [x] 5.3 验证四条 stream 发布均生效（task/persist/knowledge_import/webhook）

## 6. 测试

- [x] 6.1 回声拒收（API 层）：gm- 前缀返回 200 空 pair 且不发布任务；ww 前缀正常入链
- [x] 6.2 回声丢弃（消费者）：gm- 前缀任务直接完成，不调 LLM/不回发/不落库
- [x] 6.3 换序：落库异常 → 不调用 send_message、结果 DROP；落库成功 → send_message 被调用
- [x] 6.4 字符串落库：conversation_id=`R:10742606173158961` 创建/追加成功；JWT 路径 str(users.id) 写入与查询全链路（创建/列表/追加）通过
- [x] 6.5 XDEL：SUCCESS/DROP 后条目被删、RETRY 保留；maxlen 发布参数断言
- [x] 6.6 全量 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70` 通过；`ruff format . && ruff check .` 无告警
- [x] 6.7 WebSocket 续聊链路：str 列下续聊归属校验（auth）与第2条建壳（create_with_messages）正常（覆盖 2.7 三处适配，评审 C1）
- [x] 6.8 回发业务失败：`send_message` 返回 False（HTTP 通、业务码失败）→ 终态 SUCCESS、记 error 日志、已落库记录保留且不重试（评审 S2 契约）

## 7. 验证与收尾

- [x] 7.1 对照三个 spec delta 逐条 Scenario 核验行为
- [x] 7.2 输出测试报告（含既有 PEL 死信清理指引：上线后重启消费者触发 purge，或手工 XACK），提示用户归档（/opsx:archive）

## 8. 代码审查修复（2026-09-09 max 级审查）

- [x] 8.1 [C1] `decode_raw_message` 条目 ID 改从 `raw_message["message_ids"][0]` 提取（`message.message_id` 为 FastStream 随机 UUID 非 Redis 条目 ID，原实现 XDEL 无效）；空 ID 跳过 XDEL
- [x] 8.2 [W4] 补真实 `RedisStreamParser` 链路测试（parser→decoder→handler→XDEL 端到端 + 空条目 ID/形态异常用例）
- [x] 8.3 [W1] 入口回声拒收上移至 IP 白名单之前（避免白名单恢复期回声 403 诱发重推风暴）
- [x] 8.4 [W2] `SendMessageRequest` int→str 归一化 validator 扩展覆盖 messageId/conversationId（与 senderId 同因，避免 422 重推循环）+ 归一化测试
- [x] 8.5 [W3] WS 续聊新测试改用 `patch.object` 自动恢复，消除模块属性 mock 污染
