# 企微应用推送客户端单例化 — 设计

## Context

- 现有实现：`app/utils/wecom_api_client.py`（纯 HTTP，每次 `async with httpx.AsyncClient` 即弃）、`app/utils/wecom_token_cache.py`（模块级 dict 缓存 + 每键 asyncio.Lock）、`app/services/wecom_notify_service.py`（编排，唯一调用方 `chat_analysis_report`）
- 项目单例先例：`app/core/llm_client.py`（模块级工厂 + threading.Lock 双检）、`app/core/redis.py`（async 锁双检）、`app/core/qdrant.py`（`__new__` 双检 + `reset_qdrant_client_for_test`）
- 部署形态：api / consumer / scheduler 三个独立进程（k8s Deployment），仅 scheduler 有推送调用方；deploy 侧 `WEWORK_BOT_AGENT_ID/SECRET`（secret）与 `WEWORK_BOT_RECEIVERS/WEWORK_BOT_TAGS`（configmap）已接线，api/consumer 暂不接线
- 已验证事实：tagid=24（T-智能客服推送人员）经真实冒烟可达；企微 markdown 上限 2048 字节（现代码 4000 是缺陷）；token 失效码 40014/42001；多进程各自持 token 缓存无需分布式锁（同 secret 每 7200s 至多 3 次获取，远低于限制）

## Goals / Non-Goals

**Goals:**

- 单例类收敛 HTTP + token 管理 + 错误语义，连接池复用
- 接收人三态（成员/部门/标签），标签推送落地（config.py 字段 + 读取逻辑）
- 修正 2048 截断缺陷，结构化返回 `WecomSendResult`
- 三进程入口优雅关闭；测试 reset 钩子；单测覆盖核心行为

**Non-Goals:**

- 不做 text/markdown 之外的消息类型（textcard/template_card 等按需后补）
- 不做本地限流（当前量级：定时报告 + 低频通知，远低于 30 条/分钟/人）
- 不做 token 缓存下沉 Redis（进程内缓存已够；未来推送场景暴增再评估）
- 不做重复消息检查（enable_duplicate_check 保持默认关闭）
- 不改 api/consumer 的 deploy 接线（无调用方；未来加调用方时随 change 补）

## Decisions

1. **单例形态：模块级工厂函数 + threading.Lock 双检**（对齐 `llm_client`/`redis` 惯例），不用 `__new__`（继承/mock 困难）、不用 FastAPI Depends（consumer/scheduler 无 app 对象，跨进程语义不一致）。类本身可实例化（测试注入假参数），"唯一"由工厂约定保证
2. **文件位置：`app/core/wecom_app_client.py`** —— 与 redis/qdrant/llm_client 基础设施客户端同级；utils 保留纯函数风格定位
3. **惰性建连：`__init__` 仅存参数，首次发送时 asyncio.Lock 双检创建 `httpx.AsyncClient`**（同 QdrantClient 模式），避免 import 期副作用
4. **token 管理：实例属性 `(token, expire_at)` + asyncio.Lock**；`expire_at - now <= 300` 触发刷新；失效自愈在发送层：`_send_with_retry` 捕获 40014/42001 → invalidate → 重取 → 重试 1 次
5. **接收人契约：`send_text/send_markdown(to_user, to_party, to_tag)` 参数化；模块级便捷入口从 settings 读取 `WEWORK_BOT_RECEIVERS + WEWORK_BOT_TAGS` 组装**（touser 与 totag 同请求携带）；`@all` 在 `to_user` 中透传并忽略 party/tag
6. **`WecomSendResult` dataclass**：`ok/errcode/errmsg/invalid_users/msgid`；网络异常返回 `errcode=-1` 的失败结果，永不向上抛（对齐现 wecom_notify_service"失败不阻塞报告"的既有语义）
7. **旧文件直接删除**（`wecom_api_client.py`、`wecom_token_cache.py`），`wecom_notify_service` 内部改调单例、对外签名与"失败仅 warning"语义不变，调用方 `chat_analysis_report` 零改动
8. **config.py：`WEWORK_BOT_TAGS: List[int] = []`**（JSON env 解析与 `WEWORK_BOT_RECEIVERS: List[str]` 同型）；`.env.example` 补 4 项注释项
9. **关闭挂载**：api lifespan shutdown / consumer broker after_stop / scheduler 退出路径调 `close_wecom_client()`；漏挂降级为 GC warning（可接受）
10. **测试隔离：`reset_wecom_client_for_test()`** 每个用例重置，规避 pytest-asyncio 每测试新事件循环导致的 "attached to a different loop"（QdrantClient 已验证此坑）

## Risks / Trade-offs

- **pytest 跨事件循环**：httpx client/asyncio.Lock 绑定 loop，单例跨测试复用会报错 → reset 钩子 + fixture 强制每用例重置（Qdrant 先例）
- **secret 轮换窗口**：缓存期内 secret 被换 → 40014 自愈覆盖；若新 secret 也取失败，按发送失败降级（warning），与现状一致
- **删除旧文件**：若有未知调用方（grep 全仓仅 `wecom_notify_service` 引用，风险已核）→ tasks 中含全仓引用复查步骤
- **截断行为变化**：4000→2048 会使原本"截断到 4000 仍被企微拒"的报告现在能送达（行为改善，非回归）
- **api/consumer 未接线**：若未来这两进程加推送调用方会拿不到 env（空配置 → 跳过推送 + warning，不会炸）→ 由 Non-Goals 记录，加调用方时补接线
