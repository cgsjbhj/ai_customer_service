## Context

聊天分析报告在 `ChatAnalysisReportService.process_slot` 中按 (report_date, time_slot) 生成：意图过滤 → 配对落库 → 六维 LLM 分析 → SQL 聚合。配对算法 `ReplyPairingService.pair` 已正确计算纯时间差 `reply_duration_seconds = (reply.msgtime − question.msgtime)/1000`，但又将其映射为 6 个分桶（under_1/1_5/5_15/15_30/over_30/unanswered）；后续 KPI、员工时效、超时清单全部围绕分桶构建，形成「多种评价」。

配对口径由 `room_service.map_roomid_to_bound_responders` 构建：`rooms.owner_staff_id` 快照 ∪「特殊分组共享负责人」配置。`room_staff_bindings` 表已被迁移 `f5a6b7c8d9e0` 删除，多人多群只能配置硬编码。员工时效 `aggregate_staff_timeliness` 按部门分组、按分桶计数，独占与共享混算；「回复量」按回合计（5 桶之和）。

群日摘要 `GroupDailyChatSummaryService.process_record` 处理 `ChatRecordDay`，但**不读写 `rooms`**；系统要求群先在 `rooms` 注册才进报告，新群需手工补登记。`RoomRepository.sync_from_chat_records` 已有批量 `on_conflict_do_nothing` upsert 能力可复用。前端 `ChatAnalysisView.vue` 用 `Promise.all` 全量并发拉 10 模块、`NCard` 平铺无折叠。

## Goals / Non-Goals

**Goals:**

- 以「绑定组」聚合根统一表达单人单群与多人多群，自带时段维度，取代单负责人快照与配置硬编码。
- 时效评价收敛为**单一纯时间口径**：等待时长 + 单一超时阈值，废弃 6 分桶。
- 指标语义明确：回复量=去重群数、发送消息量=时段全量消息。
- 员工时效按负责模式双轨（独占个人归责 / 共享首响归属+团队漏接）。
- 群日摘要脚本自动注册 `rooms`，新群不再漏报。
- 报告页折叠 + 按需懒加载。
- 事件落库快照负责模式/值班时段/是否超时，历史报告可复现。

**Non-Goals:**

- 不修改原始聊天记录、配对算法对「问题→首回复」的识别规则（仍取首条合格回复）。
- 不自动创建/启用员工、部门或绑定组（主数据仍人工运营，owner 快捷除外）。
- 不引入排班/轮班自动化（`time_slot` 仅描述「该组在该时段是否值班」）。
- 不追溯自动修复历史报告；历史报告受控重生成。

## Decisions

### 1. 绑定组为权威聚合根（取代 owner 快照与配置硬编码）

新建三表：

```
binding_groups(id, name, time_slot[day/evening/all], mode[auto/exclusive/shared],
               is_active, is_deleted, created_at, updated_at)
binding_group_members(group_id FK, staff_id FK, PRIMARY KEY(group_id, staff_id))
binding_group_rooms(group_id FK, roomid, PRIMARY KEY(group_id, roomid))
```

配对口径：群 G 在报告时段 S 的有效值班人 = G 所属、`time_slot ∈ {S, all}` 且 active 未删的全部绑定组成员并集。负责模式由并集人数派生（1=exclusive，≥2=shared）；组上 `mode='auto'` 时按派生，`mode` 显式值时以显式为准（覆盖派生，供人工强制）。

单人单群 = 一个含 1 群 1 人的绑定组。`rooms.owner` 作为 UI 快捷入口：设置 owner 时自动 upsert 一个隐式绑定组（`name='owner:{roomid}'`、`time_slot='all'`、`mode='exclusive'`、成员={owner}、群={roomid}），清除 owner 时停用该隐式组。**报告口径只读 `binding_groups`**，`rooms.owner_*` 字段仅作兼容/展示。

**理由**：「几个人共同负责几个群」是运营心智里的一等概念；聚合根保证组-成员-群一致性，比扁平多对多表更贴合业务且不易不一致。

**Alternative considered**：扁平 `room_staff_assignments(roomid, staff_id, time_slot)` 为权威，绑定组仅作录入模板。模型简单，但「绑定组」非实体，改组需重展开、易与底层漂移，故不采用。双轨（owner+绑定组并存）口径分裂、mode 派生需两处查，故不采用。

### 2. 班次建模在绑定组上

`binding_groups.time_slot` 表达该组值班时段；同一员工可在 A 组(day)、B 组(evening) 同时值班。生成 day 报告时只命中 `time_slot ∈ {day, all}` 的组。`staffs.shift` 仅展示标签，不参与配对判定。

**理由**：值班按「组 × 时段」组织，员工固有 shift 无法表达跨班次。

**Alternative considered**：员工固有 shift + 绑定组不带时段。无法表达同一员工跨班次值班，故不采用。

### 3. 超时纯时长单一口径，废弃 6 分桶

时效真相 = `reply_duration_seconds`（配对算法已算）。新增 `chat_analysis_reply_events.is_timeout` 布尔，由单一阈值（默认 900s）判定：`is_timeout = reply_duration_seconds IS NOT NULL AND reply_duration_seconds >= 阈值`。`bucket` 列**降级为遗留字段**，新评价与聚合不再依赖（保留以兼容历史数据，前端不再展示）。

- 员工时效指标：平均/中位数/P90 等待时长（秒）、超时数、超时率（超时数/已回复数）、未回复数。
- overview KPI：用「平均等待时长 + 超时数 + 超时率 + 未回复数」替代分桶分布。
- 超时会话清单：过滤条件由 `bucket IN (15_30,over_30,unanswered)` 改为 `is_timeout = TRUE OR reply_msgid IS NULL`。

**理由**：业务只关心「等多久、是否超时」一种评价；6 桶是冗余的多级评价，扭曲焦点。

**Alternative considered**：保留 6 桶仅作展示、仅统一判定逻辑。仍存在多种评价、且前端/聚合需维护双口径，故不采用。三态（按时/超时/未回复）比 6 桶简洁但仍非纯时长，且丢失「平均/P90」这类连续指标，故不采用。

### 4. 指标语义：回复量=去重群数，发送消息量=时段全量消息

- 「回复量」= 该员工在该时段有**已回复回合**的去重 `roomid` 数（群即客户，一个群只算一次）。
- 「发送消息量」= 该员工在该报告时段窗口内 `sender_type=2` 的**全部消息数**（独立于配对回合，沿用现有 `_compute_staff_message_counts` 口径）。

**理由**：业务以「群」为客户单位衡量覆盖广度，按回合计会夸大；发送消息量应反映总工作量而非仅配对内回复。

### 5. 共享组归责：首响归属 + 团队协同漏接

复用配对算法已识别的「问题→首条值班回复」：共享群回合归属首个值班回复人（个人贡献 + 时长计入其统计）；回合无人回复（`reply_msgid IS NULL` 且群 shared）计团队协同漏接，不摊个人。团队 KPI：首响时长 P50/P90、协同漏接数与漏接率。独占群未回复计唯一值班人个人漏接。

**理由**：首响归属激励抢答、口径清晰；团队漏接避免把协同失败错罚到未轮到的人。现有聚合已天然将未回复排除在个人统计外，按 mode 拆分并新增团队层即可。

**Alternative considered**：按值班人数均摊。稀释个人时效、语义模糊，故不采用。

### 6. 群日摘要脚本自动注册 rooms

`GroupDailyChatSummaryService.process_record` 在幂等检查后、摘要生成前，调用 `RoomRepository.ensure_registered(roomid, room_name)`（新增单条 upsert，`on_conflict_do_nothing(index_elements=['roomid'])`），保证摘要处理过的群必在 `rooms` 中。批量入口 `process_dates` 复用 `sync_from_chat_records` 做一次批量预同步后再逐条处理，双保险。

**理由**：报告口径依赖 `rooms` 注册；摘要脚本是最早触达新群的处理点，就地注册消除漏报。

### 7. 前端折叠 + 按需懒加载

`NCard` 平铺 → `NCollapse`/`NCollapseItem`，默认仅「一览图」展开。删除 `loadDetail()` 的 `Promise.all` 全量并发；每模块独立 `loadXxx()` + `loaded` 标记，`NCollapseItem` 由收起→展开时触发请求，已加载命中缓存。进页面仅请求 `module-status` + `overview`。员工时效拆独占/共享两块，展示时长统计（平均/P90/超时率）而非分桶。

## Design Patterns（设计模式选型）

> 选型目标：让「单人单群 / 多人多群」两套归责口径与「纯时长超时」判定**解耦、可扩展、单一真相**。

1. **聚合根 + 仓储（Aggregate Root / Repository）**——`BindingGroup` 为聚合根，封装 `members` 与 `rooms` 的一致性变更（增删成员/群在同一事务）；`BindingGroupRepository` 作为聚合仓储，提供 `load_aggregate` / `save_aggregate` 与只读的 `resolve_responders(roomids, slot)`。配对口径只通过仓储查询，service 不感知表结构。

2. **策略模式（Strategy）**——归责算法。抽象 `AttributionStrategy`（输入：群 mode + 该群回合事件；输出：个人贡献明细 + 团队漏接计数）。`ExclusiveAttribution`（未回复→个人漏接）与 `SharedAttribution`（首响归属 + 团队漏接）两个实现。`AttributionStrategyFactory.resolve(mode)` 按派生 mode 选策略。新增第三种 mode 时只需新增策略类。

3. **规约模式（Specification）**——超时判定。`TimeoutSpecification(threshold).is_satisfied(seconds)` 为唯一超时口径，事件落库的 `is_timeout` 与所有超时统计/清单均委托给它，杜绝散落的 bucket 比较。

4. **工厂 / 派生（Factory / Resolver）**——`ResponsibilityModeResolver.resolve(group_ids, slot)` 根据命中的成员并集人数派生 exclusive/shared（组 `mode='auto'` 时），或返回组显式 mode。

5. **模板方法（Template Method）**——`GroupDailyChatSummaryService.process_record` 与 `ChatAnalysisReportService.process_slot` 作为固定编排骨架（注册群/加载绑定 → 配对 → 打标 → 归责聚合 → 落库），可变步骤（归责策略、超时阈值）通过依赖注入替换，便于测试与配置。

## Risks / Trade-offs

- [历史报告无新字段] → 发布后对目标历史日期 `clear_existing=True` 重生成 day+evening，回填 `responsibility_mode`/`assignment_time_slot`/`is_timeout`。
- [bucket 降级但未删列] → 保留 `bucket` 列兼容历史数据，新代码不读写；前端移除分桶展示。后续可在独立迁移中清理。
- [owner 与隐式绑定组一致性] → owner 接口须事务内同步维护隐式组；提供对账脚本校验 owner 与隐式组一致。
- [配置下线需先迁移] → 先把 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 数据迁入绑定组并校验，再下线；顺序错误会断档。
- [超时阈值变更影响历史可比性] → 阈值作为配置项（默认 900s）；变更阈值后历史报告的 `is_timeout` 不回填，需重生成才一致，文档明示。
- [响应契约重构前后端同发布] → 同一变更同步 schema/接口/视图/测试。

## Migration Plan

1. 迁移：建 3 张绑定组表；`staffs` 加 `shift`；`reply_events` 加 `responsibility_mode`/`assignment_time_slot`/`is_timeout`。
2. 数据迁移：`rooms.owner_*` → 隐式绑定组（time_slot=all, exclusive）；`CHAT_ANALYSIS_SPECIAL_GROUP_*` → 绑定组（按群名前缀归组，time_slot=all）；历史事件回填 `is_timeout`（按阈值）。
3. 部署后端：绑定组口径 + 事件打标 + 纯时长聚合 + 策略归责 + staff-timeliness/module-status 接口 + 群摘要 upsert。
4. 部署前端：折叠 + 懒加载 + 时长展示 + 独占/共享分块。
5. 下线 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 配置。
6. 受控重生成历史报告。
7. KPI 总回合数与独占/共享覆盖摘要、超时率交叉对账。
8. 回滚：回退前后端版本；绑定组表与新列保留无害。

## Open Questions

- 无。班次建模（绑定组 time_slot）、共享归责（首响归属+团队漏接）、超时口径（纯时长+单一阈值，默认 15 分钟）、绑定组地位（权威聚合根）均已与需求方确认。超时阈值作为配置项 `CHAT_ANALYSIS_TIMEOUT_SECONDS`（默认 900），可运营调整。
