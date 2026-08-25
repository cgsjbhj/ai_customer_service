# 企微应用推送客户端单例化 — 任务

## 1. 配置层

- [x] 1.1 `app/core/config.py` 新增 `WEWORK_BOT_TAGS: List[int] = []` 字段（紧邻 `WEWORK_BOT_RECEIVERS`，JSON env 解析同型）
- [x] 1.2 `backend/.env.example` 补 4 项注释项：`WEWORK_BOT_AGENT_ID` / `WEWORK_BOT_SECRET` / `WEWORK_BOT_RECEIVERS` / `WEWORK_BOT_TAGS`

## 2. 单例客户端实现

- [x] 2.1 新建 `app/core/wecom_app_client.py`：`WecomSendResult` dataclass（ok/errcode/errmsg/invalid_users/msgid）
- [x] 2.2 实现 `WecomAppClient`：`__init__` 仅存参数；`_ensure_http` asyncio.Lock 双检惰性创建复用 `httpx.AsyncClient`
- [x] 2.3 实现 token 管理：实例级缓存 `(token, expire_at)`，提前 5 分钟刷新，asyncio.Lock 串行化并发刷新；errcode 非 0 抛内部异常
- [x] 2.4 实现 `_truncate`：UTF-8 字节 2048 上限截断（多字节安全）+ 尾部省略提示
- [x] 2.5 实现 `_send_with_retry`：40014/42001 → invalidate token → 重取 → 立即重试 1 次；网络异常返回 `errcode=-1` 失败结果不向上抛
- [x] 2.6 实现 `send_text` / `send_markdown`：`to_user/to_party/to_tag` 三态参数，`@all` 透传并忽略 party/tag；解析 `invaliduser/invalidparty/invalidtag/unlicenseduser` 记 warning；touser/totag/toparty 全空时跳过并 warning
- [x] 2.7 模块级单例：`get_wecom_client()`（threading.Lock 双检，settings 注入参数）、`close_wecom_client()`、`reset_wecom_client_for_test()`；便捷推送入口从 `WEWORK_BOT_RECEIVERS`+`WEWORK_BOT_TAGS` 组装接收人

## 3. 调用方迁移与旧代码清理

- [x] 3.1 `wecom_notify_service.send_report_markdown` 内部改调 `get_wecom_client()`，删除本地 4000 截断与 token 逻辑；对外签名与"失败仅 warning 不抛"语义不变
- [x] 3.2 删除 `app/utils/wecom_api_client.py`、`app/utils/wecom_token_cache.py`；全仓 grep 复查无残余引用
- [x] 3.3 三进程入口挂 `close_wecom_client()`：api lifespan shutdown（`app/main.py`）、consumer broker 停止钩子、scheduler 退出路径

## 4. 测试

- [x] 4.1 新建 `tests/unit/test_wecom_app_client.py`：单例复用、reset 钩子生效（每用例 fixture 重置，防跨事件循环）
- [x] 4.2 token 行为测试：有效期内复用不重取、并发刷新被锁串行化、失效自愈重试成功/重试仍失败两分支
- [x] 4.3 边界测试：2048 字节截断（含多字节字符切断安全）、`@all` 忽略 party/tag、接收人全空跳过、invaliduser 解析、网络异常返回 errcode=-1
- [x] 4.4 `wecom_notify_service` 迁移后测试：mock 单例客户端，验证签名不变、失败不抛语义保持
- [x] 4.5 全量回归：`cd backend && .venv/bin/python3 -m pytest` 全部通过；`ruff format` + `ruff check` 无警告

## 5. 验证收尾

- [x] 5.1 本地真实冒烟：`.env.development` 凭据按标签 tagid=24 推送一条 markdown，确认 errcode=0 且标签成员收到
- [x] 5.2 deploy 复核：configmap/secret/scheduler 接线四项与 config.py 字段名一致（`WEWORK_BOT_TAGS` JSON 数组格式）
