# Tasks

> 实施顺序：组 1-4 为后端（可独立部署），组 5-6 为前端，组 7 收尾。
> 前置协调：组 6 开始前确认 `reply-stats-consistency-and-drilldown` 已合并或已 rebase（见 design 风险项）。
> 本机验证命令：后端 `cd backend && .venv/Scripts/python.exe -m pytest`（全量约 44 分钟，已知基线失败见 `test_deferred_returns_placeholder` 与 test_scheduler import 顺序）；前端 `cd frontend && npx vitest run`。

## 1. 后端数据层与 LLM 需求清单

- [x] 1.1 新增 alembic 迁移：`chat_analysis_reports` 表加 nullable JSON 列 `requirement_analysis_json`，`demand_analysis_json` 保留不动；验证 `alembic upgrade head` 成功且 downgrade 可用
- [x] 1.2 在 `app/agents/chat_analysis_report/schemas.py` 定义需求清单输出 schema（items: issue_summary/requirement/priority(P1|P2|P3)/module/group/customers[{name,room_name}]），验证 schema 单测通过
- [x] 1.3 在 `app/agents/chat_analysis_report/prompts.py` 用 requirement 抽取 prompt 替换 demand 维度：注入部门表活跃组枚举 + 「待定」兜底 + P1/P2/P3 口径锚定与少样本；验证 prompt 组装单测（含动态部门注入）通过
- [x] 1.4 `app/services/chat_analysis_report.py`：`_analyze_dimensions` 将 demand 维度替换为 requirement 抽取，服务端按组分组并计算 summary（group_count/item_count/p1_count/customer_count，不信任 LLM 自报数），写入 `requirement_analysis_json`；验证 service 单测：写入结构正确、组候选来自部门表、无法归组入「待定」、LLM 关闭/失败时栏目为空不影响其余栏目
- [x] 1.5 月报路径回归：`chat_analysis_monthly.py` 不产出 requirement（月报该列为空），验证既有 `test_chat_analysis_monthly.py` 全部通过

## 2. 后端查询接口

- [x] 2.1 `app/schemas/chat_analysis_report.py` 新增需求清单响应模型（分组结构 + 逐项明细 + summary）；`app/api/endpoints/chat_analysis_report.py` 新增 `POST /chat-analysis/requirements`（报告定位参数，报告不存在返回业务错误），移除 `POST /chat-analysis/demand` 端点；验证集成测试：正常返回、报告不存在报错
- [x] 2.2 `/chat-analysis/module-status` 返回键切换：移除 `demand`、新增 `requirement`（响应不含 sentiment/risk/segmentation/demand）；验证 module-status 集成测试更新后通过
- [x] 2.3 `app/repositories/chat_analysis_report.py` 超时清单查询增加筛选参数（keyword 对客户名/群名/问题内容模糊、responder 精确、status=timeout|unanswered）并返回筛选后总数，日报与月报变体同签名；端点透传筛选参数，筛选变化语义由前端重置页码；验证集成测试：关键字/状态/回复人单选与组合筛选、总数正确、月报变体同样生效
- [x] 2.4 全局检索确认无 demand 端点残留调用方（`grep -r "chat-analysis/demand" frontend/src`），前端侧调用在组 5 一并切换

## 3. 后端统一导出

- [x] 3.1 `app/services/chat_analysis_export.py` 重构为 module 构建器注册表：overview/staff-timeliness/group-reply-stats/timeout/behavior/requirement/service-quality/product-issues/customer-volume 各一个 builder（表头与页面展示列一致，含组/优先级/来源客户列），复用既有表头填充、非法字符清洗、列宽样式；验证各 builder 单测行数据正确
- [x] 3.2 timeout builder 接入组 2.3 筛选参数；客户端筛选栏目 builder（requirement/service-quality/product-issues/staff-timeliness/group-reply-stats/customer-volume）接收同口径 filters 参数并服务端过滤；验证「筛选参数生效」单测
- [x] 3.3 新增 `POST /chat-analysis/export`：入参报告定位（日期/时段或月报月份）+ module（含 `all`：单工作簿多 sheet，sheet 名=栏目名，无数据栏目跳过，全空返回业务错误）+ filters；月报模式校验 module 属月报子集（LLM 栏目报业务错误）；移除旧 `/chat-analysis/timeout-conversations/export` 与月报变体端点；验证集成测试：各 module 导出、筛选联动、all 多 sheet、月报限制、报告不存在报错
- [x] 3.4 后端回归：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_export*.py tests/integration/test_chat_analysis_report_api.py -v` 通过

## 4. 分享页渲染器重写

- [x] 4.1 `app/services/chat_report_share_html.py` 布局重写：左侧固定栏目导航 + 右侧内容区（同时刻仅一个 section 可见），切换带 ~250ms fade/slide 过渡，窄屏(<768px)导航收纳为顶部可展开抽屉；验证渲染单测：导航栏目集正确（九栏/月报六栏）、仅选中栏目可见的初始态
- [x] 4.2 栏目渲染器替换：移除诉求内容分析渲染器，新增需求分析清单渲染器（组分块表格：客户问题汇总/提炼需求/优先级/模块/来源客户，`data-group`/`data-priority`/`data-module` 属性），空模块整块省略含导航项；验证渲染单测分块结构与空态省略
- [x] 4.3 移植模板交互控制器：chips/搜索/结果计数/客户端分页（超时清单 50 条/页）/无命中组块整体隐藏，覆盖超时清单、需求清单（组/优先级/模块/搜索）、服务效果、产品问题、员工时效、群回复统计、咨询量 TOP；验证渲染单测：控制器脚本存在且按栏目绑定 data 属性
- [x] 4.4 分享页导出与追溯：栏目级 CSV 导出（UTF-8 BOM、仅当前筛选可见行）+ 页面级「导出全部」（合并 CSV），需求清单客户名点击切换到超时清单栏目并注入筛选值；全部自由文本维持 `_esc` 转义；验证渲染单测：转义不回归、导出按钮/客户名 data 属性存在
- [x] 4.5 `chat_report_share_service.py`：分享上下文补 requirement 数据，`_RENDER_VERSION` 6→7；验证 `test_chat_report_share_service.py` 与 `test_chat_report_share_html.py` 全部通过
- [x] 4.6 月报分享页回归：月报栏目集（六栏）+「月报（整月）」标签在新布局下正确，验证月报分享渲染相关测试通过

## 5. 前端 API 契约与组合层

- [x] 5.1 `frontend/src/api/modules/chat-analysis-report.ts`：新增 `fetchRequirements`、统一 `exportReport(module, filters)`；`fetchTimeoutConversations` 增加筛选参数与总数字段；移除 demand 相关封装；类型与后端 schema 对齐；验证 TS 类型检查（`npx vue-tsc --noEmit` 或项目既有检查命令）通过
- [x] 5.2 新增 `composables/useSectionState.ts`（选中栏目、懒加载缓存、module-status 门控、切日期/报告类型重置为 overview）与 `composables/useSectionFilters.ts`（chips/搜索/计数通用逻辑，与后端导出过滤同字段口径）；验证 vitest 单测：切换触发加载与缓存、重置语义、筛选重置分页

## 6. 前端视图重构

> 前置：确认 `reply-stats-consistency-and-drilldown` 已落地或已完成 rebase，避免 `ChatAnalysisView.vue` 双线冲突。

- [x] 6.1 拆分骨架：创建 `components/SectionNav.vue`（n-menu 左导航、无数据角标、日报/月报栏目集切换）、`components/SectionStage.vue`（`<Transition>` fade+位移 ~250ms）与 9 个 `sections/*.vue` 空壳组件，`ChatAnalysisView.vue` 改为壳（筛选卡 + 布局 + 壳状态），既有数据流逐栏目平移；验证 `npx vitest run` 通过且页面可正常切换栏目
- [x] 6.2 接入 `useSectionState`：导航点击切换栏目、首次选中才加载（module-status 门控 + 缓存）、切日期/时段重置；验证 vitest：懒加载缓存与重置语义
- [x] 6.3 `TimeoutSection.vue`：服务端筛选 UI（关键字/回复人/状态）+ 分页联动（筛选变化重置页码）+ 导出按钮带当前筛选；验证 vitest：筛选参数传递与页码重置
- [x] 6.4 `RequirementSection.vue`：组分块表格 + 统计摘要卡 + 组/优先级/模块 chips + 搜索 + 计数 + 优先级口径提示条；客户名点击切换到超时清单并注入筛选、聊天记录页跳转入口；验证 vitest：筛选联动与跳转注入
- [x] 6.5 其余栏目客户端筛选：ServiceQuality/ProductIssues（类型+搜索）、StaffTimeliness/GroupReplyStats（部门+搜索）、CustomerVolume（搜索）、Behavior/Overview 无筛选；各栏目导出按钮；页面级「导出全部」；验证 vitest：各栏目筛选与导出触发（base64→Blob 下载 mock）
- [x] 6.6 月报模式接入新布局（六栏导航、无 LLM 栏目、月报超时筛选与导出）；验证 vitest：月报栏目集与空态
- [x] 6.7 前端全量回归：`cd frontend && npx vitest run` 全部通过（基线 12+ 用例扩展后无失败）

## 7. 端到端回归与收尾

- [x] 7.1 后端全量：`cd backend && .venv/Scripts/python.exe -m pytest`（约 44 分钟），除已知基线失败（`test_deferred_returns_placeholder`、test_scheduler 单跑 import 顺序）外全部通过；新增测试全部通过
- [ ] 7.2 手动场景走查（前后端 + 消费者进程启动）：日报九栏左导航切换/动画/筛选/导出、需求清单组块与客户跳转、月报六栏、旧 demand 报告不再展示诉求栏、分享页（重新生成报告后打开新链接）导航/筛选/CSV 导出/移动端窄屏
- [x] 7.3 输出测试报告（用例、结果、已知基线失败说明），提示用户归档 `/opsx:archive`
