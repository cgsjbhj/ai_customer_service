# Tasks

## 1. 实施组后端

- [ ] 1.1 新模型 `app/models/implementation_group.py`（ImplementationGroup + ImplementationGroupMember 多对多，逻辑删，`models/__init__.py` 导入）+ alembic 迁移；repository/service（list/create/update/delete，成员全量替换、员工存在性校验、组名唯一）。验证：新增 `tests/unit/test_implementation_group_service.py` 覆盖成员替换/校验/唯一性，全绿
- [ ] 1.2 端点 `app/api/endpoints/implementation_groups.py`（`/implementation-groups/list|create|update|delete`，POST，统一响应）+ `app/api/router.py` 注册。验证：`tests/integration/test_implementation_groups_api.py` 正反向用例（跨部门成员、重复组名业务错误、非法成员报错、删除后不可见），全绿

## 2. 纪要识别、解析与点评（日报组装）

- [ ] 2.1 新模块 `app/services/minutes_parser.py`：`detect_minutes`（NFKC+strip 后行首标记，宽容【#xx纪要#】变体，两种类型）与 `split_sections`（四节宽容切分、缺失空串、全不匹配兜底原文入今日工作，逐字摘录）。验证：新增 `tests/unit/test_minutes_parser.py`——用 proposal 里的真实实施/回访纪要全文（四节/两节/无节/变体标记/标记不在行首），全绿
- [ ] 2.2 新模块 `app/services/minutes_source.py`：来源适配接口 + `wecom_group` 实现（窗口内群消息标记匹配、发送人∈实施组并集、同人同日同正文合并计 1 并标 dedup、条目带 source 元数据）。验证：新增 `tests/unit/test_minutes_source.py`（成员/非成员/变体/重复合并/未绑定群照常），全绿
- [ ] 2.3 LLM 五段点评管道：`agents/chat_analysis_report/schemas.py` 加 `MinutesCommentResult`（msgid + 五段文本）、`prompts.py` 加点评 prompt（每段 ≤120 字、取材原文不得编造）；date 级批量调用（`process_date` 内、`_build_events` 前，一次产出全日点评），异常降级为无点评 + 告警，usage_tracker 记账。验证：单测（mock LLM 返回五段、断言条目挂点评；mock 抛异常断言降级不阻断），全绿
- [ ] 2.4 `chat_analysis_report.py` `_compute_minutes`（来源适配 + 解析 + 点评合并 + 组块/零纪要统计；day 槽承载、evening/night 置空）+ `process_slot` 写回 `minutes_json`（模型加列 + alembic）；纪要 msgid 并入配对排除集与其他 LLM 维度输入过滤。验证：`test_chat_analysis_report_service.py` 新增用例（入栏/非成员忽略/重复合并/配对不受影响/day 槽承载），全绿
- [ ] 2.5 schemas（MinutesResponse、module-status 加 minutes、EXPORT_MODULES/MONTHLY_EXPORT_MODULES 加 'minutes'）+ 端点 `POST /chat-analysis/minutes`。验证：`tests/integration/test_chat_analysis_report_api.py` 新增端点与 module-status 用例，全绿

## 3. 月报接入

- [ ] 3.1 `chat_analysis_monthly.py` `process_month` 复用来源适配与解析按整月窗口产出条目（**不生成点评**、零 LLM）写月报行。验证：`test_chat_analysis_monthly.py` 新增整月聚合用例（跨日多条、无点评字段），全绿

## 4. 分享页

- [ ] 4.1 `chat_report_share_service.py` `_build_share_context` modules 加 minutes 键（空判省略）；`_RENDER_VERSION` 8→9 并同步修改 `test_chat_report_share_service.py` 硬断言。验证：该测试文件全绿
- [ ] 4.2 `chat_report_share_html.py` 新增 `_section_minutes(data, monthly)`（指标卡 + 蓝底提交情况汇总条 + 卡片流：类型标签/姓名（组）/基本信息要点/五段点评/`<details>` 折叠原文；`_esc` 转义）+ `_SECTION_RENDERERS` 末位注册。验证：`test_chat_report_share_html.py` 新增渲染用例（栏目出现/编号重排/卡片与折叠原文/月报无点评/空数据省略/XSS 转义），全绿

## 5. 导出

- [ ] 5.1 `chat_analysis_export.py`：`MODULE_TITLES`/`DAILY_EXPORT_MODULE_ORDER` 加 minutes、`_build_minutes_sheet`（扁平表：组|姓名|纪要类型|基本信息|今日工作|问题及方案|明日计划|五段点评合并列|原文摘要）+ builders 注册。验证：导出用例新增（module=minutes 行一致含点评列、all 含该 sheet、月报 minutes 可导出且点评列为空），全绿

## 6. 前端

- [ ] 6.1 `api/modules/chat-analysis-report.ts`：Minutes 类型（stats/groups/comment 结构）/`getMinutes`/ExportModule 加 'minutes'/module-status 类型；`useSectionState.ts` SectionKey/SECTION_KEYS/STATUS_KEY_OF。验证：`npx vitest run` 既有用例不破
- [ ] 6.2 新建 `sections/MinutesSection.vue`（指标卡行 + 蓝底汇总条 + 卡片流：NTag 类型/姓名（组）/基本信息要点/五段点评分块/NCollapse 原文）+ `ChatAnalysisView.vue` 接入（DAILY/MONTHLY_SECTIONS 末位「实施/回访纪要」、ref/loader/reset/模板插槽）。验证：新增组件 vitest（mock 数据渲染指标卡/汇总条/卡片/空态），全绿
- [ ] 6.3 实施组管理：`api/modules/implementation-group.ts` + `views/implementation-groups/ImplementationGroupView.vue`（仿 DepartmentView + 成员多选）+ 路由 + DefaultLayout 菜单。验证：新增页面 vitest（CRUD 交互 mock），`npx vitest run` 全绿
- [ ] 6.4 `npx vue-tsc --noEmit` 通过

## 7. 回归与验证

- [ ] 7.1 后端：`ruff format` + `ruff check`（本 change 改动文件）后 `cd backend && .venv/Scripts/python.exe -m pytest`，读输出汇总行确认全绿
- [ ] 7.2 前端：`cd frontend && npx vitest run` 全绿
- [ ] 7.3 手动场景（dev 起前后端，注意本地直连生产库——只读验证 + 由用户授权的写操作）：实施组管理建组加成员；测试群发两条真实格式纪要 → 用户授权后重跑该日报告（会调 LLM 点评）→ 平台页/分享页卡片流/导出 xlsx/月报核对；非成员与变体标记行为。输出测试报告并提示归档

## Workflow follow-up

- 实施顺序：在 `timeout-any-staff-reply` 之后实施本 change；归档顺序须 `fix-report-share-feedback` → 本 change（chat-report-share 同 requirement 叠加依赖）。
- git 提交/push 由用户执行（AI 只读 git）。
- 原型参考：`openspec/changes/report-minutes-sections/prototype-workbuddy.png`（WorkBuddy CSM 日报 v3）。
