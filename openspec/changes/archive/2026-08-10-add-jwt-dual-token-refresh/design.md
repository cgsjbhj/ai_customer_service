## Context

当前认证为**单 access_token 无状态模型**（`ACCESS_TOKEN_EXPIRE_MINUTES=180`，HS256，`claims={sub, iat, exp}`）：

- 签发：`app/utils/security.py:create_access_token`
- 校验咽喉点：`app/api/deps.py:get_current_user`（解 token → 加载 user），`require_admin` 与所有受保护端点经此；`get_current_user_optional` 供 webhook 路径
- 过期行为：`decode_access_token` 抛 `ExpiredSignatureError` → 401「认证已过期」
- 前端：`src/api/request.ts` 注入 `Bearer`，遇 401/403 清 token 跳 `/login`，**无静默续期**
- WS：`src/composables/useChatWs.ts` connect 时发 `{type:'auth', token}`，仅握手校验一次
- Redis：项目已有 `app/core/redis.py`，`yjy_adapter`/`wecom_token_cache` 已有 token 缓存先例

**短板**：access 不可吊销、泄露窗口 3h；活跃用户每 3h 被打断重登。

## Goals / Non-Goals

**Goals:**
- access 泄露窗口从 3h 压缩到 30min
- 提供 7 天免登体验（refresh 绝对超时）
- 提供设备级防盗用（device_id 绑定 + Redis session 校验）
- 提供会话吊销能力（按设备 / 按用户）
- 前端无感续期（401 自动 refresh + 队列重放）

**Non-Goals:**
- 不做「秒级强制踢人」（WS 长连接吊销延迟到重连，靠 access 30min + 重连兜底）
- 不做多端会话同步策略（每端独立 device_id，不做跨端单点登录）
- 不引入 Redis 故障时的降级鉴权（access 30min 内若 Redis 宕机，refresh 会失败导致掉线，接受）
- 不改造 `get_current_user_optional`（webhook 路径不参与 device 绑定）

## Decisions

### D1：双 token 模型（access 30min + refresh 7d），而非滑动续期 / 纯 Redis session

**选择**：标准双 token。
**理由**：
- 滑动续期（方案 A）：活跃会话永不失效、不可吊销，安全姿态不足
- 纯 Redis session（方案 D2）：前端最简但 Redis 宕机=全员掉线，客服可用性优先不可接受
- 双 token：access 短（30min 限制泄露窗口、无需吊销基础设施）+ refresh 长（7d 体验）+ 服务端可控吊销
**备选**：方案 A 滑动续期（已否决，无吊销）；方案 D2 Redis session（已否决，强依赖 Redis）

### D2：device_id 内嵌 access_token claims（WS 场景倒逼）

**选择**：`access claims = {sub, type:"access", device_id, iat, exp}`，refresh 同样携带 device_id。
**理由**：WS 握手只用 access（WS 不碰 refresh），若 device_id 仅在 refresh claims，WS 握手无法做 Redis session 校验。内嵌 claims 后，HTTP 与 WS 共享「解 token → 拿 user_id + device_id → 算 H → 查 Redis」的同一套语义，消除协议不对称。
**备选**：WS auth 消息显式带 device_id（否决，与 token 重复且可伪造）。

### D3：Redis key 用 HMAC-SHA256 加盐哈希，jti 入 value

**选择**：
```
H = HMAC-SHA256(key=REFRESH_KEY_SALT, msg=f"{user_id}:{device_id}")
key = f"auth:refresh:{H.hex()}"
value = {active_jti, grace: [{jti, until}, ...], session_created_at}  # TTL=7d, grace 最多 _MAX_GRACE_SLOTS=5 槽
```
**理由**：
- 加盐哈希防 Redis dump 泄露后的用户去匿名化（攻击者用自增 user_id 枚举算哈希反查），秘密盐 `REFRESH_KEY_SALT` 使枚举失效；用 HMAC 而非 `sha256(salt+data)`（标准、抗长度扩展）
- jti 入 value（而非入 key）：active_jti 与 grace 列表同处一个 value，宽限命中时直接读 `active_jti`，**省掉反查索引**；一个设备一个 key 语义清晰。grace 用列表（最多 5 槽）而非单一槽位，支持 60s 宽限期内连续多次轮换不互踢（多标签页快速刷新场景），每次轮换先过滤已超时槽位再追加旧 active_jti
**代价**：value 并发更新需原子性（见 R1）。
**备选**：明文 key `auth:refresh:{user_id}:{device_id}:{jti}`（否决，泄露可枚举 + 宽限期需额外反查索引）。

### D4：轮换 + 60s 宽限期（宽限命中不增发 jti）

**选择**：每次 refresh 签发新 jti、旧 jti 进 60s 宽限；宽限命中只返回新 access + 已签发的 active refresh，**不增发新 jti**。
**理由**：
- 纯轮换：多标签页 / HTTP+WS 并发会互踢（同一 refresh 被多消费者用，立即作废旧值）
- 不轮换：被盗 refresh 可用到 7d 过期，弱化安全增益
- 轮换+宽限：60s 内兼容多消费者（多标签页共享 device_id 共享 session，宽限命中复用 active refresh），被盗重放窗口限 60s
**绝对超时**：refresh 的 `exp = session_created_at + 7d`，轮换时**不延长**（持续活跃用户第 7 天仍强制重登）。

### D5：type claim 防混用

**选择**：access 带 `type:"access"`，refresh 带 `type:"refresh"`；`/auth/refresh` 拒 `type≠refresh`，`get_current_user` 拒 `type≠access`。
**理由**：两者同密钥同算法，无 type 则可互相冒用（拿 refresh 当 access 调业务端点）。

### D6：前端 401 单飞 refresh + 等待队列

**选择**：响应拦截器遇 401 → 若未在 refresh 中则发起 refresh，期间到达的 401 请求 push 进队列 await 同一 refresh Promise；成功后用新 token 重放全部，失败则清 token 跳登录。
**理由**：轮换策略下重复 refresh 会自毁（旧 jti 已删），单飞去重是正确性前提，非优化。

### D7：WS 仅握手校验 session（模型 A），不做每消息校验

**选择**：WS connect 时校验 access + Redis session；长连接期间不持续校验。
**理由**：与现有 `chat_ws.py` 一致，零额外 Redis 查询；吊销延迟 = access 剩余寿命 + 重连周期，客服场景可接受。
**备选**：模型 B 每消息校验（否决，性能差 + 大改 WS 链路）。

### D8：吊销索引 `auth:user_devices:{user_id} → Set<device_id>`

**选择**：登录时 `SADD` device_id；按用户吊销时遍历集合算 H 删 key。
**理由**：key 加盐哈希后无法按 user_id 扫描，必须显式索引才能「吊销某用户全部设备」。索引存随机 device_id（泄露无妨）+ 明文 user_id（DB 本就有）。

## Risks / Trade-offs

- **[R1] Redis value 并发更新竞态** → refresh 时用 `WATCH/MULTI/EXEC` 保证「读 value + 过滤超时 grace 槽 + 追加旧 active_jti + 截断 5 槽 + 写回」原子性（防并发双重轮换撕裂）。WatchError 重试上限 5 次防活锁（m7），超限返回 invalid。refresh 非高频（access 30min 内不触发），竞态概率低。
- **[R2] Redis 宕机 = refresh 失败 = 用户掉线** → 接受（客服系统依赖 Redis 已是现状，如 yjy_adapter/wecom_token_cache）。运维保证 Redis 高可用。不实现降级（降级会绕过吊销，违背初衷）。
- **[R3] WS 长连接吊销延迟** → 接受，靠 access 30min 短寿命 + 重连时 session 校验兜底。秒级踢人列为 Non-Goal。
- **[R4] 60s 宽限期内被盗 refresh 可换 access** → 接受 60s 窗口（远小于不轮换的 7d）。grace 多槽位下最多 5 个旧 jti 同时 60s 有效，每槽独立 60s TTL，单设备重放窗口上限不变。
- **[R5] device_id 存 localStorage 跨标签页共享** → 符合预期（多标签页共享一个 session，避免互踢），非风险。
- **[R6] access 有效期 180→30 BREAKING** → 旧 token 自然过期无需清理；前端与后端同 change 内一起部署。
- **[R7] 改密 DB 提交与 Redis 吊销非原子（m3）** → change_password 先 commit 密码、后 revoke_user；Redis 异常时密码已改成功但旧会话未吊销（access 30min 内 / refresh 至下次刷新前仍可用）。接受该部分失败窗口——吊销失败仅 `logger.exception` 记录、不阻断改密成功响应；不做跨存储分布式事务。

## Migration Plan

1. **后端先行**：部署 access 缩短 + refresh/logout 端点 + Redis session + type claim 校验。旧 access（180min、无 type claim）部署后立即失效（`get_current_user` 拒 `type≠access`），在线用户需重登一次——符合 Q1「接受瞬间重登，不写兼容性代码」红线，无需过渡期放行逻辑。
2. **前端跟进**：部署 401 单飞拦截器 + WS 重连续期 + 双 token 存储。
3. **Redis**：新 key 命名空间 `auth:refresh:*` / `auth:user_devices:*`，与现有 key 隔离，无需迁移。
4. **回滚**：若出问题，回滚后端配置（ACCESS_TOKEN_EXPIRE_MINUTES 回 180）+ 前端拦截器；refresh 端点保留不影响（不被调用即可）。Redis 残留 key 自然 TTL 过期。

## Open Questions

- **Q1**：过渡期旧 token 兼容（R6/迁移步骤1）是否必须？若可接受「部署瞬间所有在线用户重登一次」，则无需兼容逻辑，实现更简。倾向：**接受瞬间重登，不做兼容**（符合项目「不写兼容性代码」红线）。
- **Q2**：`REFRESH_KEY_SALT` 通过 `.env` 独立注入（推荐，职责分离）还是从 `SECRET_KEY` 派生？倾向 `.env` 独立。
