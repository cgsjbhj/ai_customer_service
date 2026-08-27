# 技术设计 — 分享报告静态 HTML 页面渲染

## 1. 背景与目标

现状：`ChatReportShareService.create_or_reuse` 把 `report.report_markdown` 经 python-markdown 渲染为简陋 HTML 上传 COS，推送 COS 直链；企微内打开触发下载；页面上另有 `.md` 下载按钮。

目标：

1. 分享静态 HTML 与 `frontend/src/views/chat-analysis/ChatAnalysisView.vue` 页面观感一致（九大模块、卡片/统计卡/表格/标签/进度条），单文件自包含（内联 CSS + 原生 JS）。
2. 头部与页面筛选卡一致（聊天分析报告 + 报告日期 + 时段），不含"模型 / 提示词版本"。
3. 新增免登录渲染接口，推送链接指向接口，企微内点击直接渲染，不触发下载。
4. Markdown 产出全链路清零（服务端、API、前端、依赖）。

非目标：

- 不做前端 SSR / 分享 bundle 构建耦合（已选型：后端手写模板复刻，见权衡 §8）。
- 不改动 token 生命周期、file_record 资产登记、失效清理与每日定时推送的编排逻辑。
- 不删除 `report_markdown` DB 列与 ORM 映射（历史数据 + 防 autogenerate 误删列）。
- 分享页不包含需要登录态的交互（查看聊天跳转、导出 Excel、日期切换、分享按钮）。

## 2. 总体方案

```
签发/复用（不变的外壳，内核替换）
  ChatReportShareService.create_or_reuse(date, slot)
    ├─ Redis 复用判断（不变）
    ├─ 校验 report.status == "succeeded"（不再要求 report_markdown 非空）
    ├─ 组装渲染上下文 build_share_context(db, report)        ★ 新
    ├─ render_share_html(context) → 完整 HTML 字符串           ★ 新（app/services/chat_report_share_html.py）
    ├─ 上传 COS（content_type=text/html; charset=utf-8，不变）
    ├─ file_record 登记（download_url=COS URL，不变）
    └─ share_url = f"{REPORT_SHARE_PAGE_BASE_URL}/share/report/{token}"   ★ 变
         Redis token payload: {cos_key, file_record_id, share_url(=页面URL), date, slot}

查看（新链路）
  企微点击链接 → GET /share/report/{token}（免登录）
    ├─ Redis 查 share:token:{token} → 无 → 404 失效提示页
    ├─ COS download_bytes(cos_key) → 异常 → 500 提示页 + 告警日志
    └─ 200 HTMLResponse（Cache-Control: no-cache）
```

## 3. 渲染模块 `app/services/chat_report_share_html.py`

### 3.1 数据组装（放在 share service，渲染器保持纯函数）

`ChatReportShareService` 内新增私有方法组装上下文，数据来源与页面端点一一对应：

| 模块 | 数据来源 | 页面对应端点 |
| --- | --- | --- |
| 一、一览图 KPI | `report.overview_json` | /chat-analysis/overview |
| 二、超时会话清单 | `report_repo.list_timeout_conversations`（两步取全量：先 page_size=1 取 total，再取全部，上限 1000 条，超出截断并在区块内提示） | /chat-analysis/timeout-conversations |
| 三、员工时效分布 | `report.staff_snapshot_json` | /chat-analysis/staff-timeliness |
| 四、员工群回复统计 | `report_repo.get_group_reply_stats` | /chat-analysis/group-reply-stats |
| 五、行为数据 | `report.behavior_analysis_json` | /chat-analysis/behavior |
| 六、诉求内容分析 | `report.demand_analysis_json` | /chat-analysis/demand |
| 七、服务效果分析 | `report.service_quality_json` | /chat-analysis/service-quality |
| 八、产品/活动问题 | `report.product_issues_json` | /chat-analysis/product-issues |
| 九、客户咨询量 TOP | `report_repo.aggregate_customer_volume(date, slot, DEFAULT_TOP_N)` | /chat-analysis/customer-volume |

空模块判定与 `/chat-analysis/module-status` 同口径（`overview_json` 等判空、timeout 看 `timeout_count + unanswered_count > 0`、staff 看 departments/individual_contrib/unmatched_responders），空模块整块不渲染，与页面"无数据不展开"的表现一致。

`render_share_html(context: Dict[str, Any]) -> str` 为纯函数（不触 DB/Redis/COS），便于单测直接断言 HTML 片段。

### 3.2 模板结构（单文件自包含）

```html
<!DOCTYPE html><html lang="zh-CN">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>聊天分析报告 {date} {slot_label}</title>
  <style>/* 内联：复刻页面观感 */</style>
</head>
<body>
  <div class="report-page">           /* 背景 #f5f7f9，与 layout-content 一致 */
    <div class="filter-card">聊天分析报告 · 报告日期 {date} · 时段 {slot_label}</div>
    <div class="collapse-item">…九大模块，默认全部展开…</div>
  </div>
  <script>/* 原生 JS：区块折叠切换，约 20 行 */</script>
</body>
</html>
```

样式复刻要点（对照 `ChatAnalysisView.vue`）：

- 白底圆角卡片、区块标题左侧 4px `#2d8cf0` 竖条（`.track-title` / `.dept-title` / `.sub-title` 同款）。
- 统计卡：上方灰色小字标签 + 下方大号数值，4/5 列网格，移动端 2 列（CSS grid + media query）。
- 表格：`n-data-table` 观感（表头灰底、行分隔线 `#efeff5`、size=small 密度），外层容器 `overflow-x: auto` 适配窄屏横向滚动。
- 标签：圆角胶囊（`n-tag` 各 type 配色：info 蓝 / warning 橙 / error 红 / success 绿 / default 灰）。
- 进度条：`n-progress` line 型复刻（一次性解决率，≥80% 绿色否则橙色）。
- 折叠区块：区块头带箭头指示，默认全部展开（静态报告为快照，避免移动端逐个点击）；JS 仅做展开/收起切换。
- 差异项：P50/P90 等 hover 提示以原生 `title` 属性承载；"查看聊天 / 导出 Excel / 日期选择 / 分享按钮"不渲染（需登录态，见非目标）。

### 3.3 安全

- 渲染器内所有插值（含数字字段做 `str()` 后）统一过 `html.escape(value, quote=False)`；JSON 列中的自由文本（问题内容、话题、话术短板等）必须转义，防存储型 XSS。
- JS 不拼接任何数据，只操作固定 class 的 DOM。
- 沿用现有惯例：模板以 f-string/join 拼接（项目禁用 `%`/`format` 于用户数据）。

## 4. 免登录渲染接口

新模块 `app/api/endpoints/report_share_page.py`：

```python
router = APIRouter()

@router.get("/share/report/{token}")
async def view_share_report(token: str) -> Response: ...
```

- **GET 例外说明**：后端红线"接口必须 POST"针对数据 API；本接口是浏览器点击链接直接打开的页面渲染入口，浏览器 `<a>` 点击只能发 GET，属与 `health`/`auth` 同类的页面型例外，在 `urls.py` 单独挂载（不走 `api_router` 全局认证）。
- 流程：`get_redis_client(0)` 查 `share:token:{token}` → 无则返回 404 失效提示页（HTML，"链接已失效或过期"）；有则解析 `cos_key`，`get_cos_uploader().download_bytes(cos_key)` → `Response(content=html_bytes, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})`。
- COS 读取失败：记 `logger.exception`，返回 500 简单提示页（HTMLResponse，不走全局 JSON 异常处理器——该接口面向浏览器而非 Axios）。
- 不引入新 Redis 键；`token` 即现有 `share:token:{token}`。
- `urls.py` 注册：`app.include_router(report_share_page.router, tags=["share"])`（免认证区，与 health/auth/chat_ws 并列）。

## 5. 配置

`app/core/config.py` 新增：

```python
REPORT_SHARE_PAGE_BASE_URL: str = ""   # 服务对外基础 URL，如 https://gmcs.xxx.com
```

- `create_or_reuse` 签发时为空 → 抛 `AppException`（配置错误，明确提示需配置 `REPORT_SHARE_PAGE_BASE_URL`）。
- `.env.*` 补充该键；本地开发配 `http://127.0.0.1:8000`。

## 6. Markdown 全链路移除清单

| 位置 | 动作 |
| --- | --- |
| `app/services/chat_analysis_report.py` | 删 `_build_markdown`、`_render_staff_reply_buckets_md` 及全部 `_*_md` 辅助、`report.report_markdown = ...` 赋值、`send_report_markdown` noqa 导入 |
| `app/services/wecom_notify_service.py` | 整文件删除（仅含 `send_report_markdown`，唯一调用点已注释且本变更删除） |
| `app/api/endpoints/chat_analysis_report.py` | 删 `/chat-analysis/markdown` 端点 |
| `app/models/chat_analysis_report.py` | `report_markdown` 映射**保留**（历史数据可读；comment 改注"历史遗留，已停止写入"可选） |
| `app/services/chat_report_share_service.py` | 删 `render_report_html`、`_HTML_SKELETON`、`import markdown` |
| `backend/pyproject.toml` | 移除 `markdown>=3.5` 依赖（`uv remove markdown`，同步 lock；全局检索确认无其他 import） |
| 前端 `ChatAnalysisView.vue` | 删下载按钮、`onDownloadMarkdown`、`downloading`、相关 import |
| 前端 `api/modules/chat-analysis-report.ts` | 删 `getReportMarkdown` 与 `ReportMarkdown` 接口 |

## 7. 测试策略

后端（pytest）：

- **unit 新增 `test_chat_report_share_html.py`**：渲染冒烟（九模块齐备的 context）；空模块不渲染；头部含"聊天分析报告/日期/时段"且不含"模型""提示词"；XSS 转义（自由文本含 `<script>`）；自包含（含 `<style>`、`<script>`、viewport）。
- **unit 改写 `test_chat_report_share_service.py`**：签发返回 `{BASE_URL}/share/report/{token}` 页面 URL；upload_bytes `content_type=text/html`、文件名含 token；Redis payload `share_url` 为页面 URL、`cos_key` 为 COS Key；复用/失效/推送用例适配（mock 渲染器）。
- **integration 新增 `test_report_share_page.py`**：免登录 GET（无 Bearer）；有效 token（mock Redis + COS）返回 200 `text/html`；无效 token 返回 404 提示页。
- **unit 清理**：`test_chat_analysis_report_service.py` 删 markdown 断言；`test_wecom_app_client.py` 删 `send_report_markdown` 用例。

前端（vitest）：

- `ChatAnalysisView.spec.ts`：删下载按钮相关断言，补"按钮不存在"断言。
- `chat-analysis-report.spec.ts`：删 `getReportMarkdown` 用例。

验证：`cd backend && .venv/bin/python -m pytest`（全量 + 覆盖率 ≥70%）、`cd frontend && npx vitest run`。

## 8. 权衡与风险

- **手写模板 vs 前端 bundle**：手写模板零构建耦合、单文件 ~40-80KB；代价是页面改版时模板需人工同步（页面样式低频变更，可接受）。已与需求方确认选此方案。
- **接口代理 vs COS 直链**：代理多一跳 COS GET（内网 ~50-200ms，可接受），换取确定性 `text/html` 响应头与免下载体验；静态文件生命周期（file_record/清理）完全不变。
- **样式漂移风险**：模板与页面 CSS 常量（主色 `#2d8cf0`、背景 `#f5f7f9` 等）集中在渲染模块顶部常量区，页面调色时单点同步。
- **超时会话量**：单时段超时会话理论上可达数百条，全量嵌入控制在 1000 条上限 + 截断提示，HTML 体积可控。
