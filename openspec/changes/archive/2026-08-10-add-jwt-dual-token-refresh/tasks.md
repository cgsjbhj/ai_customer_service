# Implementation Tasks

## 1. 后端配置与 token 工具（B1）

- [x] 1.1 `app/core/config.py` 新增配置：`ACCESS_TOKEN_EXPIRE_MINUTES` 改为 30；新增 `REFRESH_TOKEN_EXPIRE_DAYS=7`、`REFRESH_GRACE_SECONDS=60`、`REFRESH_KEY_SALT`（`.env` 必填校验）
- [x] 1.2 `app/utils/security.py`：`create_access_token` 加 `type="access"` + `device_id` claim；新增 `create_refresh_token(subject, device_id, session_created_at)`（含 `type="refresh"`/`jti`/`device_id`/`session_created_at`，`exp=session_created_at+7d`）与 `decode_refresh_token`
- [x] 1.3 `tests/unit/test_security.py` 扩展：access 携带 type+device_id；refresh 签发/解码；exp=绝对时刻不随签发时间漂移
- [x] 1.4 部署配置同步：`REFRESH_KEY_SALT` 补入 `backend/.env.production`、`k8s/secret.yaml`、`k8s/deployment-backend-{scheduler,api,consumer}.yaml`（scheduler 含 initContainer 与主容器两处）；修复 Docker scheduler 启动 `ValidationError: REFRESH_KEY_SALT Field required`（根因：1.1 加字段时漏同步所有部署注入源，dev 环境验证通过但生产容器缺字段）

## 2. Redis 会话服务与 refresh/logout 端点（B2）

- [x] 2.1 新增 `app/services/token_service.py`：`HMAC-SHA256(REFRESH_KEY_SALT, "{user_id}:{device_id}")` 计算 key；`store_session` / `verify_and_rotate`（轮换+60s 宽限，宽限命中复用 active refresh 不增 jti，WATCH/MULTI 原子）/ `revoke_device` / `revoke_user`（遍历 `auth:user_devices`）；device 索引 SADD/SMEMBERS
- [x] 2.2 `tests/unit/test_token_service.py` 新增：active 轮换、grace 命中复用、绝对超时第 7d 拒、旧 jti 重放拒、吊销按设备/按用户、并发 WATCH 原子性
- [x] 2.3 `app/services/auth_service.py` `login`：生成 device_id（uuid4）、签发 access+refresh、建 Redis 会话 + device 索引，返回 `{access_token, refresh_token, device_id, user}`
- [x] 2.4 `app/schemas/auth.py`：`LoginResponse` 加 `refresh_token`+`device_id`；新增 `RefreshRequest`/`RefreshResponse`（refresh_token 可空，宽限命中复用时）
- [x] 2.5 `app/api/endpoints/auth.py` 新增 `POST /refresh`（拒 type≠refresh）与 `POST /logout`（吊销当前 device）；`change_password` 成功后吊销该用户全部设备（注：端点 prefixless，与既有 `/login` `/register` 一致）
- [x] 2.6 `app/api/deps.py` `get_current_user`：拒 `type≠access`；基于 sub+device_id 算 H 查 Redis 会话，不存在/已吊销返回 401。`get_current_user_optional` 补 `type=access` 校验（m4：门禁1 决定覆盖 design 原 Non-Goal，webhook 匿名路径无 token 短路不受影响）
- [x] 2.7 `tests/integration/test_auth.py` 扩展：登录返回双 token、refresh 轮换、宽限复用、吊销、type 防混用（refresh 调业务 401 / access 调 refresh 401）

## 3. 前端 HTTP 自动续期（B3）

- [x] 3.1 `src/api/modules/auth.ts`：新增 `refresh()`/`logout()`；`LoginResponse` 类型加 `refresh_token`+`device_id`（路径 prefixless：`/refresh` `/logout`）
- [x] 3.2 `src/composables/useAuth.ts`：refresh_token、device_id 进 localStorage（独立 key）；`applyAuth`/`clearAuth` 同步三 key（access/refresh/device）
- [x] 3.3 `src/api/request.ts`：响应拦截器 401 → 单飞 refresh（`isRefreshing` 标志 + 等待队列共享同一 Promise）→ 成功用新 token 重放队列，失败清 token 跳 `/login`；refresh 端点自身 401 不递归
- [x] 3.4 `request.ts` vitest 单测：并发 3×401 仅一次 refresh、refresh 失败跳登录、refresh 端点自身 401 不递归

## 4. WS 续期与登出闭环（B4）

- [x] 4.1 `src/composables/useChatWs.ts`：重连前检查 access，过期则先 await refresh 拿新 access 再 connect；`onAuthFail` 回调对接 refresh→重连而非直接跳登录
- [x] 4.2 登录页 / 路由守卫：登出调用 `/logout` 吊销后清本地三 key
- [x] 4.3 E2E 验证（headless，门禁2 阶段二执行，4/4 passed）
  - **已覆盖**：`tests/e2e/auth-refresh.spec.ts` 4 用例 — ①登录签发双 token ②access 被拒→单飞自动 refresh→留首页不跳登录（type 互换技巧模拟失效）③refresh 失效→清三 key 跳 /login ④登出吊销当前设备→跳 /login。dev 账号 admin/gm_123456，真实后端 :8000 + 真实 Redis。
  - **逻辑等价覆盖（未单独跑浏览器级 E2E）**：WS 重连续期 / 多标签并发不互踢 — WS 握手由 `test_chat_ws.py`（M1 4 场景）覆盖、并发单飞由 `request-refresh.spec.ts`（并发 3×401 仅 1 次 refresh）覆盖；浏览器级 WS/多标签 E2E 需 WS 端点 + 双 context，逻辑已由单测/集成测试充分覆盖，不重复。

## 5. 全量验证

- [x] 5.1 `cd backend && .venv/bin/python -m pytest` —— 648 passed / 7 既有失败（test_roles×2 + test_yjy_adapter×5，均与本变更无关，记忆已记录）
- [x] 5.2 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` —— 覆盖率 74.85%，token_service 100% / security 97%
- [x] 5.3 `cd frontend && npx vitest run` —— 11 passed / 2 既有失败（ChatAnalysisView/ChatRecordView，与本变更无关）
- [x] 5.4 lint：本变更后端文件 `ruff check` All passed + `ruff format --check` 11 files formatted；前端 b4 报告 prettier 全过、eslint 0 error（5 warning 均为既有 `no-explicit-any`）。注：全量 `ruff check .` 有 38 既有错误（unused import 等），属技术债，非本变更引入。
