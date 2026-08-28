## Why

聊天记录分析报告九大模块当前顺序为「一览图 KPI → 超时会话清单 → 员工时效分布 → 员工群回复统计 → …」，与既有规格 `staff-timeliness-reporting`（「员工时效分布 SHALL 作为第二个业务板块展示，紧随 KPI 一览图」）相悖。业务侧希望先看人员产出（员工时效、群回复统计），把超时会话清单这类长明细清单后置到第四栏，报告阅读动线更聚焦考核结论、明细垫底。

## What Changes

- 报告页九大模块顺序调整为：**一、一览图 KPI → 二、员工时效分布（独占 / 共享双轨）→ 三、员工群回复统计（全群口径）→ 四、超时会话清单（按超时阈值）**，五~九（行为数据、诉求内容分析、服务效果分析、产品/活动问题、客户咨询量 TOP）不变。
- 前端 `ChatAnalysisView.vue`：超时会话折叠区块移至员工群回复统计之后，三/四栏标题重编号。
- 后端分享页 `chat_report_share_html.py`：`_SECTION_RENDERERS` 顺序与区块标题编号同步调整。
- 分享页渲染逻辑变更 → `chat_report_share_service.py` 的 `_RENDER_VERSION` 2→3，旧分享缓存自动失效并重渲染，保证线上已分享链接展示与页面一致。
- 后端单测 `test_chat_report_share_html.py`：`_SECTION_TITLES` 顺序同步、「首个非空模块默认展开」断言改为员工时效分布。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-report-share`: 「静态报告页内容与样式」需求中九大模块组织顺序由「一览图 KPI、超时会话清单、员工时效分布、员工群回复统计、…」调整为「一览图 KPI、员工时效分布、员工群回复统计、超时会话清单、…」。

## Impact

- `backend/app/services/chat_report_share_html.py` — `_SECTION_RENDERERS` 顺序与各 `_section_*` 文档字符串中的模块编号。
- `backend/app/services/chat_report_share_service.py` — `_RENDER_VERSION` 递增。
- `backend/tests/unit/test_chat_report_share_html.py` — 模块标题顺序断言与默认展开断言。
- `frontend/src/views/chat-analysis/ChatAnalysisView.vue` — 折叠区块 DOM 顺序与标题编号。
- 不涉及 API 契约、数据结构、数据库变更；前端模块懒加载按 name 键控，不受区块顺序影响。
