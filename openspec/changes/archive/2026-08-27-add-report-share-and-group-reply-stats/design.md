# 技术设计：报告分享推送 + 员工群回复统计

## Context

现状（均已代码核实）：

- `ChatAnalysisReportService.process_slot`（`backend/app/services/chat_analysis_report.py`）已产出本变更所需的全部数据源：`list_slot_events(date, slot)` 归责事件（含 `responder_wx_user_id`/`roomid`/`responder_type`/`reply_duration_seconds`/`staff_name`，覆盖独占/共享/未绑定全部群）与 `_compute_staff_message_counts` 的 `message_count_by_wx`（时段内 sender_type=2 消息计数）。
- 企微推送已就绪：`app/core/wecom_app_client.py` 单例 + `send_markdown_to_configured`（接收人含标签 24，deploy configmap 已配 `WEWORK_BOT_TAGS: '[24]'`）；`process_date` 末尾预留了注释掉的推送钩子（`chat_analysis_report.py:1003-1006`）。
- COS 已就绪：`utils/cos_uploader.py` 的 `COSFileUploader`（同步 SDK 已用 `asyncio.to_thread` 包裹，符合异步红线），配置 `COS_REGION`/`COS_BUCKET` 已在部署中。
- 文件资产契约：`file_record` 表 `ref_count` 归零会被定时任务物理删 COS 对象（`cleanup_expired_task.py` → `file_record_service.cleanup_if_zero`，COS 删除严禁在 DB 事务内）；现有登记模式见 `chat_image_service.register_file_record`（`ref_count=1`）。
- Redis 单例：`app/core/redis.py`。
- 前端 `ChatAnalysisView.vue` 模块渐进加载（`overview/behavior/staff/volume/...`），新增模块按同模式挂载。

## Goals / Non-Goals

**Goals:**

- 全群口径员工群回复统计：聚合、落库（`group_reply_stats_json`）、查询端点、前端新栏，复用既有数据源零新增采集。
- 分享链路：`report_markdown` → 独立 HTML → COS（token 即文件名）→ Redis 双向键 30 天 → 企微推送；重新生成报告旧 token/文件即时清除；30 天到期自动清理。

**Non-Goals:**

- 不做分享链接的访问实时鉴权（静态文件走"不可猜测 URL"模式，已经用户确认；如未来需要实时校验，改为后端端点验 token → 302 COS 预签名 URL）。
- 不做免登录前端只读页（静态 HTML 取代）。
- 不改动 `wecom-app-push`/`cos-file-upload`/`file-record` 既有能力的需求语义。
- 不处理历史报告的分享回填（按需分享即可）。

## Decisions

### D1: 群回复统计复用归责事件，不新增采集

聚合方法 `_aggregate_group_reply_stats(events, message_count_by_wx, groups_raw)`：

- 过滤 `responder_type == 2 且 reply_duration_seconds 非空` 的事件 → 按 `responder_wx_user_id` 分组 → `len(set(roomid))` 即回复量（群）。
- 发送消息总数直接取 `message_count_by_wx.get(wx, 0)`。
- 员工名：事件 `staff_name` → `groups_raw` 消息 `from_user_name`（sender_type=2 建 wx→昵称映射）→ `"-"`。
- 结果按回复量（群）降序，写入报告新列 `group_reply_stats_json`（`{"items": [...]}`），与既有 JSON 列同风格。

**替代方案**：从 `messages_json` 原始消息重算配对——重复实现配对逻辑且口径会与归责事件漂移，否决。

### D2: token 存 Redis 双向键，不落 PG

```
share:report:{date}:{slot} → token                    (TTL 30d，重生成时定位旧 token)
share:token:{token}        → {"cos_key","file_record_id","date","slot"}  (TTL 30d)
```

**替代方案**：PG 报告表加 `share_token` 列（最初方案）——用户明确改用 Redis；Redis TTL 天然契合 30 天过期语义。双向键的代价换来"重生成即时失效"不需要扫键。

### D3: COS key 含 token，链接即静态文件 URL

`ai-customer-service/chat-analysis-report/{date}/{slot}/{token}.html`，token 为 `secrets.token_urlsafe(32)`（256 bit 不可猜测）。访问 URL 复用 `cos_uploader` 现有 `_make_url` 规则。失效强制执行 = 删文件（重生成主动删 + 到期定时清理），与 Redis TTL 同步。

**替代方案**：后端端点验 token + 302 预签名 URL——违背"静态 HTML 链接"需求，否决（留作未来升级路径）。

### D4: file_record 登记 ref_count=1，新增 upload_source=3

上传成功后按 `chat_image_service.register_file_record` 模式登记：`ref_count=1`、`upload_source=3`（报告分享HTML）、`upload_status=3`、`file_type="html"`、`business_module="chat-analysis-report"`、`uploader="system"`。**不做 md5 去重复用**（每次分享是独立 COS 对象，token 在 key 中）。

失效/过期删除一律走既有契约：事务内 `decrement_ref_returning` → commit → 事务外 `cleanup_if_zero`。

### D5: HTML 用 Python-Markdown 渲染 + 内联 CSS 模板

`markdown.markdown(report_markdown, extensions=["tables", "fenced_code"])` 转 HTML，包一层内联 CSS 的 HTML 骨架（适配企微移动端窄屏：max-width、表格横向滚动、字号）。依赖选型已同用户确认（Python-Markdown 约 4k star，低于 5000 红线但为该领域事实标准）。

**替代方案**：零依赖按 JSON 字段拼模板——代码量大且与 `report_markdown` 双份真相，否决。

### D6: 推送复用 `send_markdown_to_configured`，自动推送为每日 08:30 独立定时任务

- 手动：`POST /chat-analysis/share/push {date, slot}` → ShareService 确保链接 → 推送 markdown（标题 + 日期/时段 + 链接，远小于 2048 字节）→ 无论推送成败都返回链接。
- 自动：新增 `backend/scheduler/chat_analysis/share_push_task.py`（`@task` 注册，每日 08:30 Asia/Shanghai）——为**前一日**（报告 03:00 批处理前一日数据）`succeeded` 的各时段报告 `create_or_reuse` 签发链接，汇总为**一条** markdown（每时段一行链接）推送一次；`REPORT_SHARE_AUTO_PUSH`（默认 `false`）开关控制；前一日无成功报告则跳过仅记日志。
- 不在 `process_date` 挂即时推送钩子：03:00 批处理 + 08:30 推送分离，避免一天多次推送打扰。
- 接收人不新增配置，天然命中标签 24。

### D7: 失效时机挂在 process_slot 成功写回处

`process_slot` 状态置 `succeeded` 写回后调用 `ShareService.invalidate(date, slot)`：读 `share:report:{date}:{slot}` → 有旧 token 则删双向 Redis 键 → decrement ref（事务内）→ commit → `cleanup_if_zero`（事务外）。`clear_existing=True` 路径同样经过 `process_slot`，天然覆盖；`clear_by_date` 硬删报告行不影响本逻辑（invalidate 只依赖 Redis 键）。

### D8: 过期清理用新每日定时任务，不依赖 COS 生命周期规则

新增 `backend/scheduler/chat_analysis/share_cleanup_task.py`（`@task` 注册，每日凌晨报告批处理后运行）：扫 `business_module='chat-analysis-report' 且 created_at < now - REPORT_SHARE_TOKEN_TTL_DAYS` 的 file_record → 逐条 decrement → 事务外 `cleanup_if_zero`。与 Redis 30 天 TTL 同步到期。

**替代方案**：COS 桶生命周期规则（运维配置）——零代码但 file_record 行会残留悬空，且不可随配置项调整，否决（可作为额外兜底由运维自行加配）。

## Risks / Trade-offs

- [静态文件无实时鉴权，URL 泄露即永久可访问（直到文件被删）] → token 256 bit 不可猜测；重生成/到期即删文件；设计文档已明示，未来可升级 D3 替代方案。
- [Redis 键与 file_record 双写，进程中断可能不一致（Redis 写了、file_record 未写）] → 顺序为 COS 上传 → file_record 落库 → 最后写 Redis；Redis 缺失仅导致重复分享时重新上传（幂等生成新 token），不会产生坏链接。
- [invalidate 时 COS 删除失败残留孤儿文件] → `cleanup_if_zero` 失败记日志，文件随 30 天清理任务兜底删除。
- [Python-Markdown 渲染表格依赖 `tables` 扩展，报告 markdown 中表格语法需为 GFM 管道表] → 现有 `_build_markdown` 产出即管道表，单测覆盖渲染冒烟。
- [重生成 invalidate 与并发分享请求竞态（分享读到旧 token 的瞬间被删）] → 概率极低且后果仅为链接 404，可接受；不引入分布式锁。

## Migration Plan

1. alembic 迁移：`chat_analysis_report` 加 `group_reply_stats_json`（JSONB 可空）；不涉及存量数据回填。
2. `pyproject.toml` 加依赖 `markdown>=3.5`。
3. 配置新增（`.env.example` + deploy configmap 同步）：`REPORT_SHARE_TOKEN_TTL_DAYS=30`、`REPORT_SHARE_AUTO_PUSH=false`。
4. 上线顺序：后端（含迁移）→ 前端 → 按需开启 `REPORT_SHARE_AUTO_PUSH`。回滚：关闭开关 + 回滚迁移即可，分享文件由清理任务自然过期。

## Open Questions

- baidu 占位链接推送的来源已确认不在本仓库（全历史 grep 为零），推定金松手动测试客户端所发——不影响本设计，上线后由 share/push 统一接管链接推送。
