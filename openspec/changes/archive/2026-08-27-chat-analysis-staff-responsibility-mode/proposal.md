## Why

聊天分析报告当前把所有员工放在同一套时效口径里混算，且时效评价维度过多、指标语义不清，导致结论失真、不可运营：

- **班次**：白班（day）/ 晚班（evening）员工混在一起，看不出各班次表现。
- **负责模式**：「单人单群」（一人独占一群，漏接=个人失职）与「多人多群」（N 人共管 M 群，任一人回即响应，漏接=团队协同）混在同一张表里，两种口径不可比却被合并。
- **时效评价过多**：现有 6 个分桶（under_1/1_5/5_15/15_30/over_30/unanswered）构成多种「评价」，而真正的业务诉求只有一种——「客户发送 → 负责人回复」的纯等待时长是否超时。
- **指标语义不清**：「回复量」当前按回合计（5 桶之和），但业务要的是「回复的客户（群）数」去重；「发送消息量」口径未明确为「当日全量消息」。
- **绑定不可运营**：`rooms.owner_staff_id` 是单负责人快照（`room_staff_bindings` 表已被迁移 `f5a6b7c8d9e0` 删除），多人多群只能靠 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 配置硬编码，无法表达「几个人共同负责几个群」。
- **群主数据需手工预注册**：系统要求群先在 `rooms` 注册才进入报告，但群日摘要脚本（`GroupDailyChatSummaryService.process_record`）不自动注册，新群会漏报。
- **前端**：`ChatAnalysisView.vue` 用 `Promise.all` 一次性并发拉 10 个模块、`NCard` 平铺无折叠，首屏重、信息过载。

## What Changes

- **绑定组为权威聚合根**：新建 `binding_groups(id, name, time_slot, mode)` + `binding_group_members(group_id, staff_id)` + `binding_group_rooms(group_id, roomid)`。配对口径 = 群所在、按时段（day/evening/all）命中的 active 绑定组成员并集；负责模式由并集人数派生（1=exclusive，≥2=shared）。单人单群 = 含 1 群 1 人的绑定组；`rooms.owner` 作为「生成该隐式绑定组」的 UI 快捷入口，报告口径只认绑定组。
- **班次建模在绑定组上**：`binding_groups.time_slot` 表达该组值班时段；同一员工可在不同组不同时段值班。`staffs.shift` 仅作展示标签，不参与配对。
- **超时改为纯时长单一口径**：废弃 6 分桶；时效真相 = `reply_duration_seconds`（已由配对算法算出的纯时间差）。评价只用一种——等待时长是否超过单一阈值（默认 900s/15min）。员工时效改为「平均/中位数/P90 等待时长 + 超时数 + 超时率 + 未回复数」；overview 与超时会话清单同步改为基于时长阈值。
- **指标语义明确**：「回复量」= 该员工有回复的**去重群数**（群即客户）；「发送消息量」= 该员工在该报告时段内 `sender_type=2` 的**全量消息数**。
- **共享组归责**：首响归属（首个值班回复人记个人贡献）+ 团队协同漏接（全员未回才算，不摊个人）+ 团队首响 P50/P90、协同漏接率。
- **事件打标**：`chat_analysis_reply_events` 回填 `responsibility_mode` 与 `assignment_time_slot` 快照；新增 `is_timeout` 布尔（基于阈值），`bucket` 列降级为遗留字段、新评价不再依赖。
- **群日摘要脚本自动注册群**：`GroupDailyChatSummaryService.process_record` 处理每条记录前 upsert `rooms`（不存在则按 roomid+room_name 新增，复用 `on_conflict_do_nothing`）。
- **接口**：`/chat-analysis/staff-timeliness` 重构为 `{exclusive, shared, unmatched_responders}` + `mode` 过滤；新增 `POST /chat-analysis/module-status`；超时清单改时长阈值过滤。
- **前端**：`NCard` 平铺 → `NCollapse` 折叠（默认仅一览图展开）+ 按需懒加载（删 `Promise.all` 全量并发，`loadedSet` 缓存）；员工时效拆独占/共享两块，展示时长统计而非分桶。
- **下线配置**：历史 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 数据迁入绑定组后移除该配置项；受控重生成历史报告回填新字段。

## Capabilities

### New Capabilities

- `binding-group-assignment`: 绑定组聚合根（组-成员-群-时段），负责模式派生，配对口径数据驱动。
- `chat-reply-timeout-metric`: 纯等待时长时效指标 + 单一超时阈值，废弃 6 分桶。
- `chat-analysis-report-progressive-loading`: 报告页模块折叠与按需懒加载。
- `chat-record-room-auto-register`: 群日摘要脚本自动 upsert 注册群主数据。

### Modified Capabilities

- `staff-timeliness-reporting`: 员工时效按负责模式拆独占/共享双轨，回复量=去重群数、发送消息量=时段全量消息，时效改为时长统计，新增 mode 过滤。

### Removed

- `special-group-responder-binding`: 被 `binding-group-assignment` 取代（配置驱动 → 绑定组数据驱动），相关需求移除。

## Impact

- 后端模型与迁移：新建 3 张绑定组表；`staffs` 加 `shift`；`chat_analysis_reply_events` 加 `responsibility_mode`/`assignment_time_slot`/`is_timeout`，`bucket` 降级；新增 alembic 迁移。
- 后端服务/仓储/接口：`room_service`（绑定组口径）、`ChatAnalysisReportService`（策略归责 + 时长聚合）、`chat_analysis_report` 仓储与端点、`group_daily_chat_summary` 服务（rooms upsert）、`schemas/chat_analysis_report`。
- 前端：`ChatAnalysisView.vue`（折叠 + 懒加载 + 时长展示 + 独占/共享分块）、`api/modules/chat-analysis-report.ts` 契约。
- 测试：绑定组聚合根仓储单测、归责策略单测（独占/共享）、纯时长超时聚合单测、staff-timeliness/module-status API 集成测试、群摘要 upsert 单测、前端 vitest 折叠与懒加载。
- 数据：受控重生成历史报告回填新字段；不修改原始聊天记录。
