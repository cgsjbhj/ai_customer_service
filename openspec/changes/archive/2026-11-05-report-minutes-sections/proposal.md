# Proposal

## Why

实施工程师每日在企微群以固定标记（【##实施纪要##】/【##回访纪要##】）提交实施与回访纪要，目前散落聊天记录，无沉淀、无归集、无提炼。需要把它们识别解析进聊天分析报告（平台页、分享页、导出、月报），按实施组归集，并对每条纪要生成结构化点评；数据源当前为群聊记录，后续将接入其他平台（部分信息不在客户群发），架构须保留来源扩展性。

## What Changes

- **新增「实施组」实体与管理**：独立实施组（组 = 员工集合，可跨部门、一人可属多组），系统中心新增「实施组管理」页（组 CRUD + 成员多选维护），不与部门体系耦合。
- **纪要识别（数据源抽象）**：定义纪要来源抽象（本期适配器 = 群聊消息：任意群、`sender_type=员工`、正文以【##实施纪要##】/【##回访纪要##】开头，宽容兼容【#xx纪要#】等 #/## 变体；发送人须为实施组成员；同人同内容重复提交合并计 1 条并标注）。条目携带 `source` 字段（首版仅 `wecom_group`），为后续平台数据源（如 CRM 外勤）预留统一接入位——**本期不做其他数据源**。
- **分节解析（纯算法）**：按"一、基本信息 / 二、今日（重点）工作（内容） / 三、客户问题及方案 / 四、明日计划"分节切分；回访纪要通常仅前两节；解析失败整段原文兜底；原文逐字摘录不改写。
- **LLM 五段式点评（token 消耗预期内）**：对每条纪要生成五段式点评——问题/方案、当日工作、老板视角、异常、提示（原型 WorkBuddy CSM 日报口径）；date 级批量一次调用、失败降级为无点评不阻断报告；点评随条目存 `minutes_json`；**月报不生成点评**（月报纪要栏仅条目与统计，维持月报零 LLM 约束）。
- **报告新增合并栏目「实施/回访纪要」**（日报第十栏、月报第七栏），形态按原型（`openspec/changes/report-minutes-sections/prototype-workbuddy.png`）收敛为三块：
  1. **指标卡**：实施纪要数、回访纪要数、参与人数、当日零纪要人数；
  2. **提交情况汇总条**：按实施组成员核对当日提交情况（谁零纪要），蓝底横条；
  3. **纪要卡片流**：每条纪要一卡——标签（实施/回访）+ 姓名（实施组）+ 客户名·第 N 天 + 时间/时长 + 五段式点评 + 折叠的纪要原文。
- **四出口全覆盖**：平台日报页、分享页静态 HTML（`_RENDER_VERSION` 递增）、统一导出 xlsx（module `minutes`：扁平表——组|姓名|纪要类型|基本信息|今日工作|问题及方案|明日计划|五段点评合并列|原文摘要；含「导出全部」sheet）、月报（整月窗口重扫条目，无点评）。
- **口径保护**：纪要消息不作为配对有效回复、不进入其他 LLM 栏目输入；仍计入发送消息量与员工群回复统计。
- **存储**：report 表新增 `minutes_json` 列（含条目与点评）；月报复用同列。

无既有接口破坏性变更；新表/新列均为增量。原型中的"外勤打卡表"（CRM 来源）不在本期范围，仅以数据源抽象预留。

## Capabilities

### New Capabilities

- `implementation-group`: 实施组的模型、管理接口与前端管理页（组 CRUD、成员多对多维护）。
- `report-minutes`: 纪要来源识别（含数据源抽象）、分节解析、LLM 五段式点评、按实施组归属与栏目展示契约（指标卡/汇总条/卡片流；平台页/分享页/导出/月报四出口）。

### Modified Capabilities

- `chat-report-share`: 「静态报告页内容与样式」模块枚举由九大改为十大，新增纪要栏渲染（卡片流形态）。
- `chat-report-section-export`: 「统一栏目导出端点」module 集合新增 minutes（日报与月报子集均支持，扁平表）。
- `chat-report-leftnav-layout`: 「左侧栏目导航布局」「月报复用导航模型」栏目枚举加入纪要栏（日报第十、月报第七）。
- `chat-analysis-monthly-report`: 月报栏目集加入纪要条目栏（条目为纯算法解析、月报不生成 LLM 点评，不违背"月报不调 LLM"约束）。

## Impact

- **backend**：`app/models/`（ImplementationGroup/ImplementationGroupMember + report 表 minutes_json + alembic）、`app/services/minutes_parser.py`（识别/分节纯函数）、`app/services/chat_analysis_report.py`（来源适配 + 组装 + date 级 LLM 点评批调用 + process_slot 写回 + 配对/LLM 输入过滤）、`app/agents/chat_analysis_report/`（五段点评 prompt 与 schema，复用 `_invoke_json` 管道与用量统计）、`app/services/chat_analysis_monthly.py`（整月条目聚合）、schemas/端点/分享页渲染（卡片流 + 指标卡 + 汇总条）/导出 sheet、新实施组 repository/service/端点。
- **frontend**：纪要栏目组件（指标卡 + 汇总条 + 卡片流，非表格）、ChatAnalysisView/useSectionState 接入、api 模块、实施组管理页 + 路由 + 菜单。
- **费用**：每日约 = 纪要条数（~10-25）× 1 次点评调用（deepseek-v4-flash，短输入输出），token 消耗预期内。
- **测试**：后端（解析/点评降级/组装/渲染/导出/API/实施组 CRUD）与前端（栏目组件/管理页）按规范补齐。
