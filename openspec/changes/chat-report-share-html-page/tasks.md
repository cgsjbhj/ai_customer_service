## 1. 配置与渲染模块（后端）

- [x] 1.1 `app/core/config.py` 新增 `REPORT_SHARE_PAGE_BASE_URL: str = ""`，`.env` 系列补充该键（本地 `http://127.0.0.1:8000`）。
- [x] 1.2 新建 `app/services/chat_report_share_html.py`：`render_share_html(context) -> str` 纯函数，单文件自包含模板（内联 CSS 复刻页面观感 + 原生 JS 折叠交互），头部仅"聊天分析报告/报告日期/时段"，所有插值 `html.escape`，样式常量集中在模块顶部。
- [x] 1.3 新增单测 `tests/unit/test_chat_report_share_html.py`：九模块渲染冒烟、空模块省略、头部无"模型/提示词"、XSS 转义、含 style/script/viewport、移动端 meta。

## 2. 分享服务改造（后端）

- [x] 2.1 `chat_report_share_service.py`：删除 `render_report_html`、`_HTML_SKELETON`、`import markdown`；`create_or_reuse` 签发条件改为仅 `status == "succeeded"`。
- [x] 2.2 `create_or_reuse` 内组装渲染上下文（`overview_json`/`staff_snapshot_json`/`behavior_analysis_json`/`demand_analysis_json`/`service_quality_json`/`product_issues_json` + `get_group_reply_stats` + `aggregate_customer_volume(DEFAULT_TOP_N)` + `list_all_timeout_conversations` 全量取数、上限 1000 条截断提示；空模块判定与 module-status 同口径），调用 `render_share_html` 生成 HTML。
- [x] 2.3 `create_or_reuse` 返回 `share_url = f"{REPORT_SHARE_PAGE_BASE_URL}/share/report/{token}"`；未配置时抛 `AppException`；Redis token payload 的 `share_url` 存页面 URL、`cos_key` 不变；file_record `download_url` 仍存 COS URL。
- [x] 2.4 改写 `tests/unit/test_chat_report_share_service.py`：页面 URL 断言、payload 断言、渲染器 mock、复用/失效/推送/汇总推送用例适配。

## 3. 免登录渲染接口（后端）

- [x] 3.1 新建 `app/api/endpoints/report_share_page.py`：`GET /share/report/{token}`，Redis 校验 → `download_bytes(cos_key)` → `Response(bytes, media_type="text/html; charset=utf-8", Cache-Control: no-cache)`；无效 token 404 提示页、COS 异常 500 提示页 + `logger.exception`。
- [x] 3.2 `app/urls.py` 免认证区挂载该 router（与 health/auth/chat_ws 并列，不进 `api_router`）。
- [x] 3.3 新增集成测试 `tests/integration/test_report_share_page.py`：免登录访问、有效 token 200 text/html（mock Redis/COS）、无效 token 404。

## 4. Markdown 全链路移除（后端）

- [x] 4.1 `chat_analysis_report.py`：删 `_build_markdown`、`_render_staff_reply_buckets_md` 及全部 `_*_md` 辅助方法、`report.report_markdown` 赋值、`send_report_markdown` noqa 导入。
- [x] 4.2 删除 `app/services/wecom_notify_service.py`（唯一函数 `send_report_markdown` 已无调用方）。
- [x] 4.3 `endpoints/chat_analysis_report.py` 删 `/chat-analysis/markdown` 端点。
- [x] 4.4 `uv remove markdown` 移除依赖（全局检索确认无其他 import），同步 lock。
- [x] 4.5 清理相关测试：`test_chat_analysis_report_service.py` markdown 断言、`test_wecom_app_client.py` 的 `send_report_markdown` 用例。

## 5. 前端移除下载链路

- [x] 5.1 `api/modules/chat-analysis-report.ts`：删 `getReportMarkdown`、`ReportMarkdown` 接口。
- [x] 5.2 `ChatAnalysisView.vue`：删"下载报告 (.md)"按钮、`onDownloadMarkdown`、`downloading` 及相关 import。
- [x] 5.3 更新 vitest：`ChatAnalysisView.spec.ts`（按钮不存在断言）、`chat-analysis-report.spec.ts`（删 getReportMarkdown 用例）。

## 6. 全量验证

- [x] 6.1 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 全部通过。（922 passed，覆盖率 83.65%）
- [x] 6.2 `cd frontend && npx vitest run` 全部通过。（99 passed，vue-tsc 类型检查通过）
- [ ] 6.3 手工冒烟：启动后端 + 前端，页面分享推送 → 企微/浏览器打开推送链接免登录渲染，对照页面核对九模块样式一致、头部无"模型/提示词"；确认下载按钮已移除。
