# Design

## Context

五个问题的代码现状（详见 proposal）：

1. 两个规则抽屉均为固定宽度：`frontend/src/views/console/ConsoleView.vue:365`（绑定推断规则 560px）、`:409`（超时分档规则与白名单 600px，行内 5 列 grid `:464-469` 必然拥挤）。项目无任何既有拖拽实现；naive-ui ^2.40.1 的 NDrawer 原生支持 `resizable`/`default-width`/`min-width`/`max-width`。
2. 分享页是后端生成的自包含静态 HTML（`backend/app/services/chat_report_share_html.py`，交互逻辑在 `_JS_TEMPLATE` 字符串内）：`sectionCsv`（约 :394）把 `pg-hidden`（非当前分页）与 `hidden`（被筛选）的行一并跳过，而全量数据（上限 `_MAX_TIMEOUT_ITEMS=1000`）本就嵌在 DOM 中。
3. 推送接收人现有三套互不相通的机制：手动推送 `send_share_push`（`chat_report_share_service.py:335-363`）直读 env（`send_markdown_to_configured`）；定时推送走统一出口 `push_report_markdown`（`report_push_service.py:20-49`，读 system_configs `report_push.receivers` 回落 env）；超时提醒走 room_bindings 按人路由（`reply_timeout_remind.py:206`）。控制中心「报告推送」卡片（ConsoleView.vue:284）配置的接收人对手动推送不生效。
4. 群名关键词为自由文本输入，仅 placeholder「群名关键词(可选)」；匹配语义在 `reply_timeout_rules.py:108-110`（群名包含子串，留空=全部群），用户不可见；无候选来源。
5. 秒/分钟混用：配置层秒输入（ConsoleView 全局阈值 `:267-274`、规则阈值 `:420`），展示层 `format.ts:14-20`（「45s」）与后端 `_fmt_duration`/`_format_duration`（「45秒」/「X分Y秒」）粒度不一，而规则名 placeholder、分桶标签、记录页已用分钟语义。

## Goals / Non-Goals

**Goals:**

- 5 条反馈全部闭环，且三处时长格式化实现（前端 format.ts、分享页 `_fmt_duration`、导出 `_format_duration`）规则完全一致。
- 不引入新依赖、不改数据库 schema、不改 API 字段名与单位（`threshold_seconds`/`reply_duration_seconds` 保持秒）。

**Non-Goals:**

- 分享页嵌入数据量上限（1000 条截断）提升或分批拉取——分享页免登录且禁止依赖后端鉴权接口，超出嵌入集的数据不在页内。
- 报告推送按群绑定负责人（room_bindings）分发——绑定规则的推送路由属超时提醒场景，报告为跨群聚合内容，仍按控制中心配置的固定接收人推送。
- 平台页服务端筛选/分页口径、导出接口契约变更。
- 既有 token 分享页的强制失效（沿用"报告重新生成时重建"既有规则）。

## Decisions

### D1 抽屉：用 NDrawer 原生 resizable，不引第三方库

`n-drawer` 加 `resizable` + `:width`（ref）+ `@update:width` + `min-width`/`max-width`。默认宽度：绑定推断规则 560→720px，分档规则 600→760px；min 480px，max `min(1280px, 90vw)`（以计算值传入，避免小屏溢出）。宽度不做持久化（会话内 ref 保持即可）。顺带给 `RoomBindingsDrawer.vue`（420px，群绑定编辑）加同样 resizable 能力保持一致，默认宽不变。

备选：自研 mousedown/mousemove 拖拽（项目零先例，维护成本高）或引 vuedraggable（超范围）——均否决。

### D2 分享页导出全量：`sectionCsv` 只过滤筛选、不过滤分页

`sectionCsv` 中 `tr.classList.contains('pg-hidden')` 条件移除，仅保留 `hidden`（筛选语义）。「导出全部」复用 `sectionCsv`，自动生效。测试对 `_JS_TEMPLATE` 做字符串断言（断言过滤条件仅剩 `hidden`），并保留既有渲染断言。

### D3 手动推送：改调统一出口，接收人逻辑收敛到一处

`send_share_push` 的发送环节由 `send_markdown_to_configured`（直读 env）改为调用 `report_push_service.push_report_markdown`（读 system_configs `report_push.receivers`/标签，回落 env）；消息内容（报告日期/时段/链接 markdown）不变，label 用"报告分享推送"。"推送失败不影响链接签发、仅记日志"语义保持。三套接收人机制收敛为：报告推送（定时+手动）一套配置、超时提醒一套绑定路由，env 仅作回落。

备选：在端点层重新实现一遍配置读取——重复逻辑，否决。

### D4 时长分钟格式：统一定义与三端对齐

统一规则（存秒，展示换算）：`null`→「未回复」；`s < 60`→「<1分钟」；`total_min = ceil(s/60)`，`h, m = divmod(total_min, 60)`，`h ≥ 1`→「X时Y分」，否则「X分钟」。

落地位置：
- 前端 `format.ts` `formatDuration` 重写（「45s」→「<1分钟」，「X分Y秒」→「X分钟」），各 Section 引用处无需改动（签名不变）。
- 后端 `chat_report_share_html._fmt_duration`、`chat_analysis_export._format_duration` 同规则重写（顺带消除前后端「45s」vs「45秒」的不一致）。
- 导出表「平均等待(秒)」列改为「平均等待(分钟)」，数值 `ceil(avg_reply_seconds/60)`。
- 超时提醒文案（`reply_timeout_remind.py:59-61/155-158/316-319`，现为 floor 分钟）统一为 ceil 规则。
- 记录页 `TimeoutRecordsView.vue:43` 的 `Math.round(x/60)` 改 ceil 对齐。

备选：接口直接改回分钟字段——破坏 `*_seconds` 契约与存量数据语义，否决。

### D5 阈值分钟录入：UI 层换算，契约不动

ConsoleView 新增分钟 ref（如 `thresholdMinutes`）：读取 `Math.round(threshold_seconds/60)` 展示，保存 `×60` 提交；`n-input-number` min=1 / max=60 / step=1 / 精度 0。分档规则行同理（新增规则默认 5 分钟=300 秒）。TS 类型 `threshold_seconds: number` 不变；后端校验（60–3600 秒）不动，仅校验与 schema 描述文案改为分钟口径（"1–60 分钟"）。

### D6 群名关键词：说明文案 + NAutoComplete 候选

placeholder 与抽屉顶部说明补语义（"群名包含该关键词才命中本规则，留空=全部群，如填「央厨」命中所有群名含「央厨」的群；多人多规则取最小阈值"）。输入控件由 `n-input` 换 `n-auto-complete`（允许自由输入），候选来自既有群列表接口（`api/modules/room.ts`），抽屉打开时加载、客户端前缀/子串过滤。

## Risks / Trade-offs

- [分钟化损失秒级精度（16分15秒→17分钟）] → 用户已确认；原始秒值仍在接口与存储中可回溯。
- [`_JS_TEMPLATE` 为内嵌字符串 JS，无类型检查、易改坏] → 仅删一个过滤条件，改动面最小；字符串断言测试锁定行为。
- [手动推送接入统一出口后，配置了空接收人列表时的行为] → 沿用 wecom-app-push 既有语义：三态寻址均未配置时跳过发送并记 warning，不报错、不影响链接返回。
- [抽屉 max-width 在窄屏溢出] → max 取 `min(1280px, 90vw)` 计算值。
- [存量阈值秒值非 60 整数倍（如 370 秒）导致分钟展示出现非整] → 展示四舍五入，保存以分钟值覆盖；值域校验保证新值合规。
- [旧 token 分享页仍为旧格式（时长含秒、导出仅当前页）] → 接受；报告重新生成时按既有规则重建为新版。

## Migration Plan

无 DB 迁移、无契约变更：部署即生效，回滚即回滚代码。system_configs 中已存的 `threshold_seconds`（全局与规则内）单位为秒、无需转换，新 UI 自动换算展示。
