# 报告分享推送 + 员工群回复统计

## Why

两个需求同源（聊天记录分析报告）：

1. 现有「员工时效分析」只统计**已绑定**的群（设计意图：仅绑定组覆盖的群参与考核），管理层无法看到员工在**全部群**的回复覆盖情况，未绑定群的员工活跃数据成为盲区。
2. 报告生成后无法分发：企微推送链路（`wecom-app-push`）虽已就绪，但只推 Markdown 全文（2048 字节截断、无排版），且 `process_date` 中的自动推送仍处于注释状态。需要一个可转发、有有效期控制的分享机制，把完整报告以静态 HTML 形式通过机器人推送给管理层。

## What Changes

- 报告新增「员工群回复统计」模块（不区分绑定关系的全群口径）：
  - 复用现有归责事件（`attribution_events`）与员工消息量（`message_count_by_wx`），按 `responder_wx_user_id` 聚合：回复量（群）= 该员工回复过的去重群数；发送消息总数 = 时段内 sender_type=2 消息计数
  - 报告表新增 `group_reply_stats_json` 列（alembic 迁移），`process_slot` 第 4 步同步聚合写回
  - 新增 `POST /chat-analysis-report/group-reply-stats` 端点 + 前端渐进加载新栏（列：企微id / 员工名 / 回复量（群） / 发送消息总数，回复量降序）
- 报告分享链路（静态 HTML + Redis token + 腾讯 COS）：
  - 新增 `ShareService`：`report_markdown` 渲染独立 HTML（Python-Markdown，内联 CSS 适配企微移动端）→ 上传 COS（key 含 `secrets.token_urlsafe(32)` token）→ Redis 双向键（TTL 30 天）→ 返回 COS 访问 URL
  - COS 文件登记 `file_record`（`ref_count=1`，`upload_source=3` 报告分享HTML，`business_module="chat-analysis-report"`），防止被零引用清理任务误删
  - 新增端点：`POST /chat-analysis-report/share`（签发/复用 token 返回链接）、`POST /chat-analysis-report/share/push`（签发 + 企微推送链接，走既有 `send_markdown_to_configured`，命中标签 24）
  - 失效语义：报告重新生成（`process_slot` 成功写回）→ 删 Redis 双向键 + 事务外 `cleanup_if_zero` 删旧 COS 文件；Redis 30 天 TTL 到期 + 新增每日定时任务清理过期分享 file_record（decrement → `cleanup_if_zero`）
  - `process_date` 末尾预留推送位接入 ShareService（开关 `REPORT_SHARE_AUTO_PUSH`，默认关）
  - 前端报告页加「分享推送」按钮（复制链接 + 触发企微推送）
- 新增依赖：Python-Markdown（`markdown`，含 tables 扩展）

## Capabilities

### New Capabilities

- `staff-group-reply-stats`: 员工群回复统计——全群口径（不区分绑定关系）的员工回复群数与发送消息量聚合、存储、查询与展示
- `chat-report-share`: 报告分享——静态 HTML 生成与 COS 托管、Redis token 签发/复用/失效（30 天）、file_record 登记（ref_count=1）、企微机器人链接推送、过期清理

### Modified Capabilities

（无——复用 `wecom-app-push`、`cos-file-upload`、`file-record` 既有能力，不改变其需求）

## Impact

- **后端**：`app/services/chat_analysis_report.py`（新增聚合方法）、新增 `app/services/chat_report_share_service.py`、`app/repositories/chat_analysis_report.py`、`app/api/endpoints/chat_analysis_report.py`、`app/models/chat_analysis_report.py`（新增列）、alembic 迁移、`app/core/config.py`（新增配置项）、`backend/scheduler/chat_analysis/`（过期分享清理任务）
- **file_record 枚举扩展**：`upload_source` 新增 `3=报告分享HTML`（既有 1=知识库 2=聊天图片不变）
- **前端**：`frontend/src/views/chat-analysis/ChatAnalysisView.vue`（新栏 + 分享按钮）、`frontend/src/api/modules/chat-analysis-report.ts`
- **依赖**：新增 `markdown`（Python-Markdown，约 4k star，为 Python 生态 Markdown 渲染事实标准，低于项目 5000 star 红线，已经用户确认）
- **运维**：无新增中间件；COS 复用现有桶；Redis 复用现有实例
- **测试**：后端 pytest（聚合单测 + ShareService 单测 + 端点集成测试）、前端 vitest（新栏 + 分享按钮）
