# 设计: 延长 webhook 会话映射 TTL 至 10 分钟并在回复时刷新

## Context

- 现状：`WebhookService.resolve_session`（`app/services/webhook_service.py`）以 `GET`→（命中）`SET` 续期 /（未命中）`SET` 新建 uuid 维护 `webhook:session:{conversation_id}` 映射，`_SESSION_TTL = 90`。消费者 `_write_conversation` 只按 session_id 归并会话，映射过期即裂出新会话（生产 CSV 实证 88.25s/120.7s 间隔裂会话）。
- 约束：本项目 Redis 多命令操作必须封装 Lua 脚本原子执行（用户指令）；`webhook-agent-consumer` 既有 spec 要求"消费者全路径不产生 RETRY/PEL 滞留"。
- 基础设施：`RedisClient` 已具备 Lua 加载/执行能力（`app/core/redis.py`），但 `app/core/lua_scripts/` 目录尚未存在、无任何使用者；`init_lua_scripts` 无调用方，`execute_lua_script` 内置磁盘懒加载 + NoScriptError 自动重载，WEB 与消费者进程均无需启动接线。

## Goals / Non-Goals

**Goals**
- 映射 TTL 90→600 秒；接入与回复两个时点都刷新 TTL。
- 映射解析原子化：消除"GET/SET 间隙复活旧值"与"并发首条消息双 uuid 裂会话"两个竞态。
- 回复侧刷新不得引入 RETRY（落库已完成的约束下）。

**Non-Goals**
- 不改变 `_write_conversation` 的归并键（仍是 session_id）；不引入按 conversation_id 兜底归并——本变更只延长会话存续窗口，会话语义不变。
- 不处理 `conversations.user_id` 列存 `R:` 前缀值的问题（属既有 Decision，另行讨论）。
- 不做 TTL 可配置化（保持模块常量，与现状一致）。

## Decisions

### Decision 1: `resolve_session` 用 Lua 脚本原子化（而非 GET+SET 两步）

新增 `app/core/lua_scripts/webhook_session.lua`：

```lua
local cached = redis.call('GET', KEYS[1])
if cached then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    return cached
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[1]))
return ARGV[2]
```

- Python 侧预生成候选 uuid 经 `ARGV[2]` 传入；脚本返回最终生效的 session_id（命中返回既有值，未命中返回候选值）。
- 修复三个竞态：① GET 与 SET 间隙 key 过期、无条件 SET 复活旧 session_id；② 命中路径 SET 无条件写覆盖并发新映射；③ 并发首条消息双双 miss 各生成 uuid、同群瞬间裂两个会话（Redis 单线程执行 Lua 天然串行，后到者返回先到者的 session_id）。
- 失败语义 fail-loud：`execute_lua_script` 三次重试后返回 `False` 时，`resolve_session` 抛 RuntimeError → 端点 5xx → 有机云重推。不写非原子降级路径（不写兼容代码）。

### Decision 2: 回复侧刷新用单命令 `EXPIRE`，不包 Lua

刷新语义是"仅对现存映射续期"，`EXPIRE key ttl` 单命令原生原子（key 不存在返回 0、无副作用），不构成多操作，按"多操作才包 Lua"的约束无需 Lua。`RedisClient` 新增 `expire(key, ttl) -> bool` 方法（`@_async_reconnect_decorator`，与 `get/set/exists` 同层）。

### Decision 3: 消费者刷新的异常必须吞掉（spec 强制，非防御式编程）

`WebhookAgentConsumer.process_message` 在回发尝试之后（`send_ok` 为 True/False 两路径汇合处、末条日志之前）调用 `WebhookService().refresh_session_ttl(conversation_id)`，整体 try/except 只记日志。理由：此刻落库+回发已完成，任何外抛（含 Redis 异常）→ BaseConsumer 判 RETRY → 消息重投 → `call_agent` 重跑 → 重复落库重复回发，直接违反 webhook-agent-consumer"全路径零 RETRY"既有要求。回发抛异常路径（PermanentConsumerError）走不到刷新，自然不刷。

### Decision 4: TTL 常量 600 保持模块级私有

`_SESSION_TTL = 600`，不进 settings。与现状一致；Lua 脚本经 `ARGV[1]` 接收 TTL 不在脚本内硬编码。

### Decision 5: 不给 `init_lua_scripts` 加启动接线

懒加载路径已闭环（未注册 → 磁盘读 .lua → script_load；evalsha NoScriptError → 重载重试）。首次调用多一次磁盘读+script_load，量级可忽略；接线反而要同时改 app 与 consumer 两个启动入口，收益为负。

### Decision 6: `_write_conversation` 并发安全（评审整改）

Lua 收敛使并发首条消息从「各自 uuid 裂会话（两条回复都送达）」变为「同 session_id 撞 `conversations.session_id` 唯一约束 → IntegrityError → DROP 吞回复且 XDEL 不重投」——必须兜底：

- SELECT 加 `.with_for_update()`：对齐 `repositories/conversation.py append_message` 的既有行锁写法，串行化已存在行的 messages_json 追加（治丢失更新）。
- FOR UPDATE 对不存在的行无间隙锁，并发首条的真正防线是唯一约束：INSERT 包在 `begin_nested()` savepoint 内，撞 `IntegrityError` 时 savepoint 自动回滚（外层事务不受影响），随后重查（此时先到方已提交、READ COMMITTED 新快照可见）走追加分支。重查仍为 None 才上抛（真异常）。
- 消费者会话内仅此一处写库，savepoint 与整体 rollback 等价，取 savepoint 为规范写法。

## Risks / Trade-offs

- **[TTL 拉长放大 LLM 上下文记忆]** `session_id` 同时是 `call_agent` 的 thread_id，600s 内群消息共享同一 LLM 上下文，token 消耗与遗忘策略随会话变长而变化。→ 接受：与"不裂会话"目标一致；上下文裁剪是独立议题。
- **[600s 仍会裂会话]** 超过 10 分钟无活动的群仍开新会话（有意保留的会话切分语义，与 WS IDLE 模式对齐）。→ 已知边界，非本变更缺陷。
- **[Lua 脚本首次执行的进程冷启动]** 每个 worker 进程首次调用多一次磁盘 IO。→ 可忽略；`execute_lua_script` 的 NoScriptError 自愈覆盖 SCRIPT FLUSH。
- **[测试面变化]** `test_webhook_api.py` 的 redis mock 需由 get/set 改为 `execute_lua_script`。→ tasks 内列为显式步骤。
