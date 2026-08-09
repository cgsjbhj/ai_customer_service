# user-auth Specification

## Purpose
用户认证与会话管理能力契约：登录签发双 token（access_token 30 分钟 + refresh_token 7 天绝对超时）并生成设备级 device_id；access/refresh 携带 type claim 防混用；refresh 轮换含 60s 宽限期（宽限命中复用 active refresh 不增发新 jti），绝对超时不因轮换延长；Redis 会话以 `HMAC-SHA256(REFRESH_KEY_SALT, "{user_id}:{device_id}")` 加盐哈希为 key，支持设备级与用户级吊销；access_token 不可即时撤回靠 30min 自然过期兜底；前端 401 自动单飞续期、WS 重连续期。

## Requirements
### Requirement: 登录签发双 token 与设备标识

系统 SHALL 在用户登录成功后，同时签发 access_token（30 分钟有效期）与 refresh_token（7 天绝对超时），并为本次会话生成唯一 device_id。access_token 与 refresh_token 的 claims 中 SHALL 均包含 `device_id`。

#### Scenario: 登录成功签发双 token

- **WHEN** 客户端以合法凭据调用 `POST /auth/login`
- **THEN** 系统返回 `{access_token, refresh_token, device_id, user}`，其中 access_token 的 `exp = now + 30min`、`type="access"`、含 `device_id`；refresh_token 的 `type="refresh"`、含 `jti` 与 `device_id`

#### Scenario: 登录时建立 Redis 会话与设备索引

- **WHEN** 登录签发 refresh_token 完成
- **THEN** 系统 SHALL 在 Redis 写入 `auth:refresh:{H}`（`H = HMAC-SHA256(REFRESH_KEY_SALT, "{user_id}:{device_id}")`），value 含 `active_jti` 与 `session_created_at`，TTL=7d；并 `SADD` device_id 到 `auth:user_devices:{user_id}`

### Requirement: access_token 校验含 type 防混用与会话校验

`get_current_user` 依赖 SHALL 校验 access_token 的 `type="access"`、签名、未过期；并基于 token 中的 `sub` 与 `device_id` 计算 `H` 查询 Redis 会话是否存在。非 access 类型、会话不存在或已吊销的 token MUST 被拒绝。

#### Scenario: 拒绝用 refresh_token 调用业务端点

- **WHEN** 请求携带 `type="refresh"` 的 token 调用受保护业务端点
- **THEN** 系统返回 401 且不加载用户

#### Scenario: 会话被吊销后 access 拒绝

- **WHEN** 该 device_id 对应的 Redis 会话 key 已被删除（吊销），但 access_token 自身未过期
- **THEN** 系统返回 401，提示登录已失效

### Requirement: refresh_token 轮换与 60s 宽限期

`POST /auth/refresh` SHALL 校验 refresh_token 的 `type="refresh"`、签名、未过期，且其 jti 命中 Redis 会话的 `active_jti` 或 `grace` 列表（多槽位，最多 5 个，每槽独立 60s TTL）中某未超时槽位。命中 active 时 SHALL 签发新 access + 新 refresh（新 jti），旧 jti 追加进 `grace` 列表进入 60s 宽限期；命中 grace 时 SHALL 只返回新 access 与已签发的 active refresh，**不增发新 jti**。新 refresh 的 `exp` MUST 等于 `session_created_at + 7d`（轮换不延长绝对超时）。

#### Scenario: active 命中正常轮换

- **WHEN** 客户端用合法 refresh_token（其 jti = 会话 active_jti）调用 `/auth/refresh`
- **THEN** 系统将旧 `active_jti` 追加进 `grace` 列表、签发新 jti 设为新 `active_jti`，返回新 access_token 与新 refresh_token；旧 jti 保留 60s 宽限 TTL（列表超 5 槽则截断最早槽位）

#### Scenario: grace 命中复用 active refresh（多标签页并发）

- **WHEN** 客户端用处于 60s 宽限期的旧 jti（命中 `grace` 列表中某未超时槽位）调用 `/auth/refresh`
- **THEN** 系统返回新 access_token 与当前 active refresh_token，**不增发新 jti**，不修改 active_jti

#### Scenario: 绝对超时后 refresh 被拒

- **WHEN** 距 `session_created_at` 已超过 7 天，客户端调用 `/auth/refresh`
- **THEN** 系统返回 401，要求重新登录

#### Scenario: 旧 jti 重放被拒

- **WHEN** 客户端用一个已超过 60s 宽限期的旧 jti 调用 `/auth/refresh`
- **THEN** 系统返回 401

### Requirement: 会话吊销

系统 SHALL 提供 `POST /auth/logout` 吊销当前 device_id 的会话（删除对应 `auth:refresh:{H}`）。系统 SHALL 支持按用户吊销其全部设备会话（遍历 `auth:user_devices:{user_id}` 计算各 H 并删除）。access_token 不可即时撤回，靠 30min 自然过期兜底。

#### Scenario: 登出吊销当前设备

- **WHEN** 已认证用户调用 `POST /auth/logout`
- **THEN** 系统删除当前 device_id 对应的 Redis 会话 key；该设备后续 HTTP 请求因 `get_current_user` 会话校验即时返回 401（access_token 签名虽 30min 内有效，叠加会话校验即时失效）；refresh 立即失效；已建立的 WS 长连接不会立即断开（D7 仅握手校验），延迟到下次重连握手被拒

#### Scenario: 用户改密吊销全部设备

- **WHEN** 用户修改密码成功
- **THEN** 系统遍历 `auth:user_devices:{user_id}` 删除其所有设备的会话 key，该用户所有设备的 refresh 立即失效

### Requirement: 设备标识稳定性

device_id 在单次登录会话的生命周期内 SHALL 保持不变——access 过期换发、refresh 轮换均保留同一 device_id；仅重新登录才生成新 device_id。

#### Scenario: refresh 轮换保留 device_id

- **WHEN** refresh 轮换签发新 access_token 与新 refresh_token
- **THEN** 两个新 token 中的 `device_id` 与原会话 device_id 相同

### Requirement: WebSocket 握手校验会话

WS connect 握手 SHALL 校验 access_token（`type="access"`、签名、未过期）并基于 `sub`+`device_id` 查询 Redis 会话存在；会话不存在或 token 无效返回鉴权失败。长连接建立后 SHALL NOT 对每条消息重复校验会话。

#### Scenario: 握手时会话有效则认证通过

- **WHEN** 客户端 WS connect 时发送的 access_token 合法且对应 Redis 会话存在
- **THEN** 系统认证通过、建立连接，返回鉴权成功信封

#### Scenario: 握手时 access 已过期则鉴权失败

- **WHEN** 客户端 WS connect 时 access_token 已过期
- **THEN** 系统返回鉴权失败，客户端 SHALL 先执行 refresh 取得新 access 后重连

#### Scenario: 已建立连接不随会话吊销立即断开

- **WHEN** WS 连接已建立后，该 device_id 的会话被吊销
- **THEN** 当前 WS 连接不会立即断开，直到客户端下次重连时握手校验失败

### Requirement: 前端 401 自动续期与单飞去重

前端响应拦截器 SHALL 在收到 401 时发起 refresh；refresh 进行期间到达的其他 401 响应 SHALL 排队等待同一 refresh 结果，成功后用新 token 重放原请求；refresh 失败 SHALL 清除 token 并跳转登录页。

#### Scenario: access 自然过期自动续期（不重新登录）

- **WHEN** access_token 因 30 分钟到期失效，而 refresh_token 仍在 7 天有效期内，用户在不活跃超过 30 分钟后再次访问收到 401
- **THEN** 前端自动调用 `POST /auth/refresh` 换取新 access_token 并重放原请求，用户无感继续，**不跳转登录页**

#### Scenario: 并发 401 单飞一次 refresh

- **WHEN** 多个在飞请求同时收到 401
- **THEN** 前端仅发起一次 `/auth/refresh`，全部请求使用新 token 重放成功

#### Scenario: refresh 失败跳转登录

- **WHEN** refresh 请求返回 401（refresh 也已失效）
- **THEN** 前端清除本地 token 并跳转登录页
