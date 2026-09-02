# 月报增加超时会话清单栏目（仅白天时段）+ Excel 导出

## Why

月报目前只有纯统计栏目（KPI/员工时效/群回复/行为/咨询量），**没有超时会话明细**；而分享页的「四、超时会话清单」区块对月报槽位（time_slot=month）按单日单槽查询必然为空——运营在月报里看不到当月哪些会话超时，需要逐日翻日报。

需求：月报增加「超时会话清单」栏目，**规则与日报相同**（纯时长口径：`is_timeout=True` 或未回复，按等待时长降序），但**只统计白天 09:00–18:30 时段（day 槽）**的超时记录，并支持 **Excel 导出**。

## What Changes

- **仓储区间查询**：`ChatAnalysisReportRepository` 新增 `list_timeout_conversations_range` / `list_all_timeout_conversations_range`（月区间 + 指定槽集合，过滤与排序规则与日报单日查询完全一致）
- **月报清单 API**：`POST /chat-analysis/monthly-timeout-conversations`（按 `report_month` 查询，分页，响应复用日报清单 schema）与 `POST /chat-analysis/monthly-timeout-conversations/export`（全量导出 xlsx，复用 `build_timeout_xlsx` 列与格式化）
- **月报分享页修复**：`_build_share_context` 对 month 槽改用「月区间 + day 槽」查询，月报分享页超时清单区块从恒空变为真实数据；`_RENDER_VERSION` 升版使旧链接自动重渲染；月报页清单区块标注口径「仅统计白天(09:00-18:30)时段」
- **月报聚合任务不改动**：清单为实时查询（与日报清单同模式，不落库、不加 LLM、不加新 JSON 列）

## Capabilities

### New Capabilities

- `monthly-timeout-conversation-list`: 月报超时会话清单——区间查询规则、分页 API、Excel 导出、分享页区块

### Modified Capabilities

- `chat-analysis-monthly-report`: 月报新增「超时会话清单（仅 day 时段）」纯统计栏目

## Impact

- 后端：`app/repositories/chat_analysis_report.py`（区间清单查询）、`app/services/chat_analysis_export.py`（月度导出）、`app/api/endpoints/chat_analysis_report.py`（2 个新端点）、`app/schemas/chat_analysis_report.py`（月度请求 schema）、`app/services/chat_report_share_service.py`（month 槽上下文分支 + 渲染版本）
- 口径说明：月报 KPI（overview）的超时数统计 day+evening 两槽，清单仅 day 槽，两者条数 intentionally 不一致（需求如此）；清单内「提问时间」列含 MM-DD 可区分日期
- 前端（后端合入后追加接入）：月报 Tab 栏目映射加入 timeout（第四栏，月报共六栏）、清单加载/导出按模式分流到月度端点、区块内标注「仅统计白天(09:00-18:30)时段」；`ChatAnalysisView.vue` + `api/modules/chat-analysis-report.ts` + vitest 用例
- 测试：仓储区间查询单测、导出服务单测、端点集成测试、分享页 month 槽渲染测试、前端 vitest（API 模块 + 视图月报模式）
