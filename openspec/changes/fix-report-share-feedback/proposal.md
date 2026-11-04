# Proposal

## Why

超时提醒/报告功能上线后收到一线使用反馈 5 条，均为可用性与一致性问题：控制中心两个规则抽屉过窄且不可拖拽、分享页超时清单导出只能导出当前页、报告页手动推送未按控制中心配置的推送人发送、分档规则的"群名关键词"输入无任何语义提示、超时时长在配置与展示层秒/分钟单位混用。本批次集中修复，避免用户持续踩坑。

## What Changes

- **规则抽屉加宽可拖拽**：控制中心「绑定推断规则」（现 560px）与「超时分档规则与白名单」（现 600px）抽屉默认加宽至可完整容纳表单，并支持拖拽边缘调整宽度（naive-ui NDrawer 原生 `resizable`，不引入新依赖）。
- **分享页导出全量**：分享页各栏目 CSV 导出改为导出当前筛选条件下的**全部数据行**（跨客户端分页），不再只导出当前分页；页面级「导出全部」随之全量。数据仍受分享页嵌入数据量上限约束（现状 1000 条）。
- **手动推送接收人与定时推送统一**：报告页手动推送（`POST /chat-analysis/share/push`）改走报告推送统一出口，接收人读控制中心「报告推送」配置（`system_configs` 的 `report_push.receivers`，未配置回落环境变量），不再直读 `.env` 绕过控制中心配置。
  - 现状澄清（回答用户提问）：绑定规则（room_bindings）目前生效于**超时提醒按人路由、报告配对归因、绑定自动维护**三处；报告推送（定时与手动）从不读绑定规则，推送人由控制中心「报告推送」卡片配置。
- **群名关键词提示明确化**：分档规则中「群名关键词」输入补充语义提示（群名**包含**该关键词才命中本规则、留空=命中全部群），并提供群名候选（datalist，来自既有群列表接口）。
- **超时时长分钟化**（配置+展示全部）：
  - 配置：全局超时阈值与分档规则阈值改按**分钟**录入（值域 1–60 分钟），存储与接口字段单位不变（`threshold_seconds`，UI 层 ×60 换算）。
  - 展示：所有用户可见的等待时长展示去掉秒——不足 1 分钟显示「<1分钟」，其余向上取整为「X分钟」，满 1 小时显示「X时Y分」。覆盖平台报告页（表格/统计卡）、分享页、Excel/CSV 导出、超时提醒文案。存储字段（`reply_duration_seconds` 等）单位不变。

无存储结构变更、无 API 字段单位变更、无接口增删，非破坏性变更。

## Capabilities

### New Capabilities

- `console-rules-config`: 控制中心规则配置（绑定推断规则、超时分档规则与白名单、全局超时阈值）的交互契约：抽屉宽度可调、字段提示语义、阈值分钟录入。

### Modified Capabilities

- `chat-report-share`: 「企微机器人推送分享链接」requirement 变更——手动推送接收人改用与定时推送一致的配置源（控制中心报告推送配置，回落 env），不再直读环境变量。
- `chat-report-section-export`: 「分享页 CSV 导出」requirement 变更——导出内容从"当前筛选后的可见数据"改为"当前筛选条件下的全部数据行（跨分页）"。
- `chat-reply-timeout-metric`: 员工时效指标展示粒度从秒改为分钟；新增"用户可见时长展示统一分钟粒度"需求。
- `timeout-conversation-excel-export`: 「导出列与格式化」中等待时长格式从「X秒/X分Y秒/X时Y分」改为分钟粒度（「<1分钟/X分钟/X时Y分」）。

## Impact

- **frontend**：`views/console/ConsoleView.vue`（抽屉 resizable、阈值分钟输入、关键词提示与候选）、`views/chat-analysis/format.ts`（formatDuration 分钟粒度）及其引用的各 Section 组件统计卡/表格列。
- **backend**：`app/services/chat_report_share_html.py`（`_JS_TEMPLATE` 的 `sectionCsv` 分页过滤逻辑、`_fmt_duration`）、`app/services/chat_report_share_service.py`（`send_share_push` 改走统一出口）、`app/services/report_push_service.py`（复用）、`app/services/chat_analysis_export.py`（`_format_duration`、平均等待表头与数值）、`app/services/system_config_service.py` 与 `app/schemas/system-config.py`（校验与描述文案改分钟口径）。
- **测试**：后端 pytest（share html 渲染、导出、推送配置）与前端 vitest（formatDuration、ConsoleView 交互）需同步新增/调整。
- **不受影响**：数据库 schema、消息队列、既有 token 有效性；分享页旧 token 的静态 HTML 保持旧格式，报告重新生成时按既有失效规则重建为新格式。
