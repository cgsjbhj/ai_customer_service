# Proposal

## Why

现有聊天分析报告（平台页 `ChatAnalysisView.vue` 与推送分享页 `chat_report_share_html.py`）栏目纵向平铺：超时会话清单等长栏目展开后页面极长，其余栏目被推到视口外难以定位收起；多数栏目只能整表平铺浏览，无法按客户/状态/组等参数筛选；仅超时会话清单支持导出。同时「诉求内容分析」栏目结论偏描述性、不可直接排期，需要升级为可执行的「需求分析清单」。模板《聊天分析报告_2026-09-21_优化版.html》已人工验证了优化方向（工具条筛选、分页、按栏目导出、需求清单、客户追溯跳转），本变更将该模板落地为产品能力。

## What Changes

- **布局重构（平台页 + 分享页）**：栏目不再纵向平铺，改为左侧导航列出全部栏目、点击切换右侧内容区；切换与内容渲染带平滑过渡动画，解决"某栏目过长导致难以折叠/定位"的问题。
- **BREAKING 移除「诉求内容分析」栏目**：前端/分享页不再展示，LLM 的 demand 维度分析不再产出，module-status 中移除该信号；历史数据列保留不动（兼容旧报告读取），仅停止写入与展示。
- **新增「需求分析清单」栏目**：LLM 从聊天记录提炼可排期需求，每项含 客户问题汇总 / 提炼需求 / 优先级（P1-P3）/ 来源客户（可追溯到企微群与超时会话）；按部门组（AI组、交付组、售后技术支持组、ka组）为主分组，业务模块（订单/采购/分拣…）作为组内标签与筛选维度。仅日报模式展示（月报无 LLM 栏目，维持现状）。
- **高级查询/筛选**：
  - 超时会话清单：服务端筛选（客户/群名关键字、回复人、状态 超时/未回复）+ 分页；
  - 需求分析清单：组 / 优先级 / 模块 chips 筛选 + 关键字搜索；
  - 服务效果分析、产品/活动问题：类型筛选 + 关键字搜索（客户端筛选）；
  - 员工时效、群回复统计、客户咨询量 TOP：部门/组筛选 + 名称搜索（客户端筛选）。
- **全栏目导出 Excel**：平台侧后端 openpyxl 生成真 xlsx（复刻超时清单导出范式，统一按 module 参数的导出端点，含"导出全部"）；分享页（免登录、无法调鉴权接口）采用模板同款客户端 CSV 导出（带 BOM，Excel 可直接打开）。

## Capabilities

### New Capabilities

- `chat-report-requirement-list`: 需求分析清单 —— LLM 提炼需求项（问题汇总/提炼需求/P1-P3/来源客户）、按部门组归类、模块标签、数据结构与生成/查询接口。
- `chat-report-leftnav-layout`: 报告左侧导航布局 —— 平台页与分享页的栏目左侧导航切换、平滑动画、懒加载触发语义。
- `chat-report-section-filters`: 报告栏目高级查询 —— 各栏目筛选参数、服务端/客户端筛选分工、筛选计数反馈。
- `chat-report-section-export`: 报告栏目导出 —— 平台后端 xlsx 统一导出端点（按 module、含全量导出）与分享页客户端 CSV 导出。

### Modified Capabilities

- `chat-analysis-report-progressive-loading`: 「报告模块折叠展示」由 NCollapse 纵向平铺改为左侧导航切换；懒加载与 module-status 语义随栏目增删（去 demand、增 requirement）同步修订。
- `chat-report-share`: 分享 HTML 栏目集变更（去诉求内容分析、增需求分析清单）、新增左侧导航布局/筛选/CSV 导出，渲染版本号升级使旧链接重新生成。
- `chat-analysis-monthly-report`: 「报告页月报 Tab 渲染」改为左侧导航模型（栏目内容口径不变）。

## Impact

- **Backend**：
  - `app/agents/chat_analysis_report/{prompts,schemas}.py` — demand 维度改为需求清单抽取（输出组/模块/优先级/客户）。
  - `app/models/chat_analysis_report.py` — 新增 `requirement_analysis_json` 列；`demand_analysis_json` 停写保留。
  - `app/services/chat_analysis_report.py`、`app/repositories/chat_analysis_report.py` — 生成管线写入新栏目、聚合与查询。
  - `app/api/endpoints/chat_analysis_report.py`、`app/schemas/chat_analysis_report.py` — 新增 requirement 查询、统一 export 端点、超时清单筛选参数；移除 demand 端点。
  - `app/services/chat_analysis_export.py` — 扩展为按 module 的 xlsx 工厂。
  - `app/services/chat_report_share_html.py`、`chat_report_share_service.py` — 分享页渲染器重写（左侧导航/动画/筛选/CSV 导出/新栏目），`_RENDER_VERSION` 升级。
- **Frontend**：`src/views/chat-analysis/ChatAnalysisView.vue` 重构（左侧导航 + 动画 + 各栏目筛选 + 导出按钮）、`src/api/modules/chat-analysis-report.ts` 契约更新。
- **测试**：后端 pytest（service/agent/export/share-html/api）+ 前端 vitest 全量回归；已知既有失败见项目备忘。
- **并行变更**：与进行中的 `reply-stats-consistency-and-drilldown`（同一视图与群回复统计区域）存在文件级冲突，实施顺序需协调。
- **成本**：LLM demand 维度替换为需求清单抽取，调用量不变（deepseek-v4-flash 生产基线不受影响）。
