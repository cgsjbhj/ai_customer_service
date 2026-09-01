# 实施任务：月报超时会话清单（仅 day 时段）+ Excel 导出

## 1. 仓储区间查询

- [x] 1.1 `ChatAnalysisReportRepository.list_timeout_conversations_range(start_date, end_date, slots, page, page_size)`：`_range_conds` + `or_(is_timeout, reply_msgid IS NULL)`，排序 `reply_duration_seconds DESC NULLS LAST, id ASC`，返回 (items, total)
- [x] 1.2 `list_all_timeout_conversations_range(start_date, end_date, slots)`：同过滤全量（导出/分享用）
- [x] 1.3 单测：槽集合过滤（day 命中/evening 排除）、跨日聚合、超时与未回复口径、分页与排序与单日版一致

## 2. 导出服务

- [x] 2.1 `chat_analysis_export.export_monthly_timeout_conversations(db, report_month)`：解析 YYYY-MM → 月区间 + `("day",)` 全量 → 复用 `build_timeout_xlsx`；文件名 `timeout_conversations_{YYYY-MM}_day.xlsx`
- [x] 2.2 单测：文件名、xlsx 往返解析（表头一致）、空清单仅表头、月份参数解析失败报错

## 3. API 端点

- [x] 3.1 `app/schemas/chat_analysis_report.py` 新增 `MonthlyTimeoutConversationsRequest{report_month, page, page_size}` 与 `MonthlyTimeoutExportRequest{report_month}`（响应复用既有清单/导出模型）
- [x] 3.2 `POST /chat-analysis/monthly-timeout-conversations`：月报行校验（不存在/未成功 → 404 AppException）→ 区间分页查询
- [x] 3.3 `POST /chat-analysis/monthly-timeout-conversations/export`：月报行校验 → 全量导出，响应结构与日报导出一致
- [x] 3.4 集成测试：两端点正向、report_month 非法、月报未生成 404、响应结构对齐日报清单

## 4. 月报分享页

- [x] 4.1 `_build_share_context` month 槽分支：区间 = `report_date.replace(day=1)`..`report_date`，`("day",)` 全量查询；清单非空才挂 timeout 模块（不再依赖 has_timeout）
- [x] 4.2 清单模块附带 `scope_note="仅统计白天(09:00-18:30)时段"`；`_section_timeout` 渲染可选说明行（日报无该字段行为不变）
- [x] 4.3 `_RENDER_VERSION` +1（旧月报分享链接自动失效重渲染）
- [x] 4.4 单测：month 槽走区间查询且仅 day、空清单省略模块、scope_note 渲染、渲染版本常量更新

## 5. 验证

- [x] 5.1 相关单测/集成文件全过（仓储 8 + 服务/导出 51 + 分享服务 21 + 分享页 16 + 月报单测 = unit 109 通过；API 集成 16 通过），ruff format/check 已跑
- [ ] 5.2 手工核对：月报分享页清单与导出 Excel 条数一致，且均为 day 槽超时/未回复记录

## 7. 线上修复（2026-09-01 生产 IllegalCharacterError）

- [x] 7.1 根因：微信消息原文携带 XML 非法控制字符 `\x0b`（8 月 11 日事件，月度导出第 7124 行）写入 openpyxl 单元格抛 `IllegalCharacterError`；`build_timeout_xlsx` 既有潜在缺陷（日报/月报导出共用），此前未遇脏数据未暴露
- [x] 7.2 修复：`chat_analysis_export._sanitize_cell_text` 剔除 `\x00-\x08/\x0b/\x0c/\x0e-\x1f`（替换为空格），应用于全部文本单元格（群名/客户/问题/回复人）；净化条数记 warning 日志
- [x] 7.3 回归测试：线上实测脏数据形态（`\x0b` 分隔多行问题文本）直调 `build_timeout_xlsx` 与月度导出端到端两用例，53 通过

## 6. 前端接入（后端合入后追加，2026-09-01）

- [x] 6.1 `api/modules/chat-analysis-report.ts` 新增 `getMonthlyTimeoutConversations` / `exportMonthlyTimeoutConversations`（report_month 口径）
- [x] 6.2 `ChatAnalysisView.vue`：月报栏目映射加入 `timeout`（第四栏，月报共六栏，行为/咨询量顺延为五/六）；清单加载与 Excel 导出按模式分流（月报 → 月度端点）；区块内标注「仅统计白天(09:00-18:30)时段」；移除月报不渲染清单的 `v-if` 与过时注释
- [x] 6.3 vitest：API 模块 2 用例（月度清单/导出请求路径与参数）；视图月报模式断言更新（六栏含超时清单+口径标注、LLM 栏目仍不出现）+ 新增「月报展开清单走月度端点」用例；前端全量 105 通过、type-check/eslint 干净
