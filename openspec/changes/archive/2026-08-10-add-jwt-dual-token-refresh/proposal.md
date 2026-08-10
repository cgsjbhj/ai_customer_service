## Why

当前认证为**单 access_token 模型**（`ACCESS_TOKEN_EXPIRE_MINUTES=180`），过期即 401 踢登录页，活跃客服每 3 小时被打断一次重登；且 access_token 一旦签发**不可吊销**，泄露风险窗口长达 3 小时。需要在不牺牲体验的前提下，缩短泄露窗口、提供设备级防盗用与会话吊销能力。

## What Changes

- **新增 refresh_token**：7 天有效期（绝对超时），存 Redis，key 采用 `HMAC-SHA256(REFRESH_KEY_SALT, "{user_id}:{device_id}")` 加盐哈希，绑定设备维度；jti 与状态存于 value
- **access_token 缩短**：有效期 `180min → 30min`（**BREAKING**，配置项变更），新增 `type="access"` + `device_id` claim（device_id 内嵌 token claims 随 token 流转，HTTP 请求头与 WS 握手消息均从 token 解析，无需额外传参——WS 场景倒逼 device_id 必须进 access 而非仅进 refresh）
- **新增 type claim 防混用**：refresh 携带 `type="refresh"` + `jti` + `device_id`；`/auth/refresh` 拒绝 `type=access`，业务依赖拒绝 `type=refresh`
- **新增 `POST /auth/refresh`**：轮换 + 60s 宽限期策略（宽限命中只返回 access + 已签发的 active refresh，不增发新 jti）
- **新增 `POST /auth/logout`**：吊销当前 device_id 下的会话（删 Redis key）
- **登录响应扩展**：`LoginResponse` 新增 `refresh_token` + `device_id` 字段
- **前端无感续期**：axios 响应拦截器遇 401 → 单飞 refresh + 等待队列重放，失败才跳登录
- **WS 重连续期**：`useChatWs` 重连前确保 access 有效（必要时先 refresh）
- **新增配置**：`REFRESH_KEY_SALT`（独立加盐密钥）、`REFRESH_TOKEN_EXPIRE_DAYS=7`、`REFRESH_GRACE_SECONDS=60`
- **新增吊销索引**：`auth:user_devices:{user_id} → Set<device_id>`，支持按用户枚举设备并吊销

## Capabilities

### New Capabilities

- `user-auth`: 用户认证与会话管理，覆盖登录签发（access + refresh）、token 校验（type 防混用）、refresh 轮换续期（60s 宽限）、设备绑定、会话吊销

### Modified Capabilities

<!-- 现有 specs 未覆盖用户登录/JWT（webhook-auth 仅管 webhook 路径鉴权跳过），故无修改项。conversation-websocket 的 connect 时验 token 这一 requirement 不变，refresh 仅改变 token 获取来源，不计入 spec 级变更。 -->

## Impact

- **后端**：`app/core/config.py`（新增配置）、`app/utils/security.py`（refresh 签发/解码、type claim）、`app/services/token_service.py`（**新增**，Redis 存/验/轮换/吊销）、`app/services/auth_service.py`（登录签发双 token）、`app/api/endpoints/auth.py`（refresh + logout 端点）、`app/schemas/auth.py`（schema 扩展）、`app/api/deps.py`（type claim 校验）
- **前端**：`src/api/request.ts`（401 单飞 + 队列）、`src/api/modules/auth.ts`（refresh/logout API）、`src/composables/useAuth.ts`（双 token + device_id 存储）、`src/composables/useChatWs.ts`（重连续期）、登录页/路由守卫（登出吊销）
- **Redis**：新增 `auth:refresh:*`、`auth:user_devices:*` 两个 key 命名空间
- **测试**：`tests/integration/test_auth.py` 扩展（refresh/轮换/宽限/吊销）、`tests/unit/test_token_service.py` 新增、`tests/unit/test_security.py` 扩展（type 校验）、前端 `request.ts` vitest（单飞队列）
