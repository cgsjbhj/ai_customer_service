## Why

当前报告分享链路存在四个问题：

1. **样式割裂**：分享静态文件由报告 Markdown 文本渲染而来（`render_report_html`），观感是"文档"，与系统内 `ChatAnalysisView` 页面（Naive UI 卡片/统计卡/表格/标签）差异巨大，管理层在手机上看到的是两种完全不同的报告。
2. **内部信息泄露**：生成文件头部展示 `模型: xxx | 提示词版本: xxx` 等实现细节，对报告阅读者无意义。
3. **移动端体验差**：推送的是 COS 直链，企微内置浏览器打开 `.html` 对象会触发下载而非直接渲染，用户必须下载文件后才能查看。
4. **冗余入口**：页面上的"下载报告 (.md)"按钮及其后端 `/chat-analysis/markdown` 端点属于旧 Markdown 分发形态，与新分享页重复且无人使用。

## What Changes

- **静态文件改为结构化渲染**：移除 Markdown → HTML 渲染逻辑；分享 HTML 直接从报告的结构化 JSON 数据（overview / staff_snapshot / behavior / demand / service_quality / product_issues 列 + 群回复统计、客户咨询量、超时会话三个聚合查询）生成单文件自包含 HTML，内联 CSS 与原生 JS（折叠交互），按页面九大模块复刻 `ChatAnalysisView` 的观感，空模块不渲染。
- **头部对齐页面**：分享页头部为"聊天分析报告 + 报告日期 + 时段"，与页面筛选卡一致；不再出现"模型 / 提示词版本"（顺带从 `_build_markdown` 亦移除该行，直至 markdown 产出整体删除）。
- **新增免登录渲染接口**：`GET /share/report/{token}`，校验 Redis token 后代理 COS 静态文件并以 `text/html` 返回；推送链接由 COS 直链改为该接口 URL，企微内点击直接渲染，无需下载。
- **彻底移除 Markdown 产出**：删除 `_build_markdown` 及全部 `_*_md` 渲染方法、`report_markdown` 落库写入、`/chat-analysis/markdown` 端点、`wecom_notify_service.send_report_markdown`、前端 `getReportMarkdown` 与下载按钮、`markdown` 依赖（DB 列与 ORM 映射保留以承载历史数据，避免 autogenerate 误删列）。

## Capabilities

### New Capabilities

- `chat-report-share`（增量）：新增"静态报告页内容与样式""分享链接渲染接口"两项需求。

### Modified Capabilities

- `chat-report-share`：分享签发条件不再要求 Markdown 非空，渲染来源改为结构化数据，返回链接改为渲染接口 URL；"分享页面静态可访问"改为经接口代理渲染、移动端免下载。

## Impact

- **后端**：`app/services/chat_report_share_service.py`（渲染与链接形态重构）、新增 `app/services/chat_report_share_html.py` 与 `app/api/endpoints/report_share_page.py`、`app/urls.py`（免认证挂载）、`app/services/chat_analysis_report.py` 与 `app/services/wecom_notify_service.py`（markdown 移除）、`app/api/endpoints/chat_analysis_report.py`（删端点）、`app/core/config.py`（新增 `REPORT_SHARE_PAGE_BASE_URL`）、`backend/pyproject.toml`（移除 `markdown` 依赖）。
- **前端**：`src/views/chat-analysis/ChatAnalysisView.vue`（删下载按钮与逻辑）、`src/api/modules/chat-analysis-report.ts`（删 `getReportMarkdown`）。
- **破坏性变更预警**：
  1. 删除 `POST /chat-analysis/markdown` 端点 —— 唯一调用方是本次同批移除的前端下载按钮，无其他消费方（全局检索确认）。
  2. 分享链接格式由 COS URL 变为后端页面 URL；已推送的旧 COS 链接在 token 有效期内仍可访问，重生成/过期后失效，行为与现状一致。
- **部署**：需在 `.env` 配置 `REPORT_SHARE_PAGE_BASE_URL`（服务对外可访问的基础 URL），否则签发分享时报业务错误。
- **数据库**：无 schema 变更（`report_markdown` 列保留，仅停止写入）。
