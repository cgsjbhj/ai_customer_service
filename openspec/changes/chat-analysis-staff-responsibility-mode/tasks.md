## 1. 数据模型与迁移

- [x] 1.1 新建 `app/models/binding_group.py`：`BindingGroup`（name, time_slot, mode, is_active, is_deleted, 时间戳）、`BindingGroupMember`（group_id, staff_id, PK(group_id,staff_id)）、`BindingGroupRoom`（group_id, roomid, PK(group_id,roomid)）；`models/__init__.py` 导入。
- [x] 1.2 `staffs` 增加 `shift`（String(16)，nullable，展示标签）。
- [x] 1.3 `chat_analysis_reply_events` 增加 `responsibility_mode`(String(16))、`assignment_time_slot`(String(16))、`is_timeout`(Boolean)、`assigned_staff_id`(FK→staffs.id)；`bucket` 保留但标注降级（新代码不写不读）。
- [x] 1.4 新增 alembic 迁移：建 3 表 + 外键 + 索引（`binding_group_rooms(roomid)`、`binding_group_members(staff_id)`、`reply_events(is_timeout)`、`reply_events(responsibility_mode)`）；downgrade 可回退。
- [x] 1.5 新增 config：`CHAT_ANALYSIS_TIMEOUT_SECONDS`（默认 900）。

## 2. 绑定组聚合根 + 配对口径

- [x] 2.1 `repositories/binding_group.py`：聚合仓储——`resolve_responders(roomids, time_slot)`（返回 `roomid → ResponderResolution(uids, mode)`，按时段命中 day/evening/all，mode 按人数派生或组显式 mode）、`ensure_owner_binding(roomid, staff_id)`（隐式组 upsert）。
- [x] 2.2 重写 `room_service.map_roomid_to_bound_responders`：入参增加 `time_slot`，委托 `BindingGroupRepository.resolve_responders`；移除 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 依赖。
- [x] 2.3 群管理接口 `bind_owner` 改为事务内调用 `ensure_owner_binding`（owner 快捷 → 隐式绑定组），保持 `rooms.owner_*` 快照同步。
- [x] 2.4 新增绑定组管理 endpoint/service/schema（save 全量替换成员/群、list、get 详情、delete），POST 风格；集成测试 2 例全绿。

## 3. 纯时长超时口径 + 事件打标

- [x] 3.1 新增 `services/timeout_specification.py`：`TimeoutSpecification(threshold).is_satisfied(seconds)`（纯时间，单一口径）。
- [x] 3.2 `_build_events` 写事件时回填 `responsibility_mode`、`assignment_time_slot`，并用 `TimeoutSpecification` 算 `is_timeout`（`reply_duration_seconds` 非空且 ≥ 阈值）；不再依赖 `_bucket_of`（配对算法保留 bucket 字段但 service 不用作评价）。
- [x] 3.3 `process_slot` 调用处传入 `time_slot` 与超时阈值。

## 4. 归责策略 + 双轨聚合

- [x] 4.1 新增 `services/attribution_strategy.py`：`AttributionStrategy` 抽象 + `ExclusiveAttribution`（未回复→个人漏接）+ `SharedAttribution`（首响归属 + 团队漏接）+ `AttributionStrategyFactory.resolve(mode)`。附 4 个单测全过。
- [x] 4.3（算法层）「回复量」= 去重 `roomid`（`replied_room_count`）；「发送消息量」按 wx 注入。*注：service 接入待 4.2。*
- [x] 4.2 `repositories` 新增 `list_slot_events` 投影；`process_slot` 用归责策略替换旧 `aggregate_staff_timeliness`，按 exclusive/shared/未绑定三轨聚合写回 `staff_snapshot_json`（service 新增 `_aggregate_staff_timeliness`/`_aggregate_unmatched`）。
- [x] 4.4 `aggregate_overview` 改为时长口径（平均等待 + 超时数 + 超时率 + 未回复数），不再返回 6 桶分布。
- [x] 4.5 `list_timeout_conversations` / `list_all_timeout_conversations` 过滤改为 `is_timeout=TRUE OR reply_msgid IS NULL`；导出（`build_timeout_xlsx` 列改"是否超时"）同步。
- [x] （前置）事件表加 `assigned_staff_id` 列（独占未回复归个人）—— 模型 + 迁移 `f7a8b9c0d1e2` 已含。

## 5. 接口与 schema

- [x] 5.1 `schemas/chat_analysis_report` 重构 `StaffTimelinessResponse` 为 `{exclusive, shared, unmatched_responders}` 双轨；`StaffTimelinessRequest` 加 `mode`；`OverviewKpi` 去 buckets 改时长口径（由 overview_json 直返）。
- [x] 5.2 端点 `/chat-analysis/staff-timeliness` 返回新结构 + mode 过滤；`/chat-analysis/overview` 返回时长口径。
- [x] 5.3 新增 `POST /chat-analysis/module-status`：各模块 JSON 非空 + timeout 是否有数据。
- [x] 5.4 超时清单端点去掉 `bucket_filter`（固定返回 `is_timeout OR 未回复`；未引入 min_seconds，简化为单一口径）。

## 6. 群日摘要自动注册 rooms

- [x] 6.1 `RoomRepository` 新增 `ensure_registered(roomid, room_name)` 单条 upsert（`on_conflict_do_nothing(index_elements=['roomid'])`）。
- [x] 6.2 `GroupDailyChatSummaryService.process_record` 在幂等检查后调用 `ensure_registered`；`process_dates` 入口先 `sync_from_chat_records` 批量预同步。
- [x] 6.3 摘要 schema 若展示群信息，回填 rooms 中的最新 room_name。

## 7. 前端折叠与按需加载

- [x] 7.1 `api/modules/chat-analysis-report.ts`：`StaffTimelinessData` 双轨结构、`OverviewKpi` 时长口径（去 buckets）、新增 `getModuleStatus`/`ModuleStatusData`、staff-timeliness 支持 `mode`、超时清单去 `bucket_filter` + 新增 `responsibility_mode`/`is_timeout`。
- [x] 7.2 `ChatAnalysisView.vue`：`NCard` → `NCollapse`/`NCollapseItem`，默认仅一览图展开；删 `loadDetail` 的 `Promise.all`。
- [x] 7.3 每模块独立 `loadXxx()` + `loaded`/`loading` 标记；展开触发懒加载，已加载命中缓存；进页面仅 `module-status` + `overview`（`ensureLoaded` 跳过无数据模块）。
- [x] 7.4 一览图改展示平均等待/已回复/超时数/超时率/未回复（移除分桶行）；员工时效拆独占/共享两块（团队 P50/P90+漏接率、个人首响贡献）+ 时长列；超时清单列改为等待时长 + 是否超时。
- [x] 7.5 前端测试重写：`chat-analysis-report.spec.ts`（mode + module-status）、`ChatAnalysisView.spec.ts`（懒加载 + 展开 staff 触发双轨）。**vue-tsc 类型检查通过**；vitest 需 node v22（本环境无 nvm/无 v22，待 G9 在 v22 环境跑）。

## 8. 历史数据迁移与配置下线

- [x] 8.1 迁移脚本 `scripts/migrate_binding_groups.py`：`rooms.owner_*` → 隐式绑定组（ensure_owner_binding）；`CHAT_ANALYSIS_SPECIAL_GROUP_*` → 每前缀一个 shared 绑定组；历史事件按阈值回填 `is_timeout`（幂等）。
- [x] 8.2 校验：迁移脚本对未命中员工表的 userid 打印 WARN；owner→隐式组、special→绑定组复用已测的仓储方法。
- [x] 8.3 下线 `CHAT_ANALYSIS_SPECIAL_GROUP_NAME_PREFIXES`/`CHAT_ANALYSIS_SPECIAL_GROUP_OWNER_USER_IDS`（config.py 已删；.env.example 无引用；room_service 注释清理）。迁移脚本内置 legacy 常量，不依赖已删 config。
- [x] 8.4 历史重生成：复用现有 `scripts/run_chat_analysis_report.py --date <D> --clear`（部署后运维执行，非代码）。

## 9. 测试与验证

- [x] 9.1 绑定组聚合根仓储单测：`resolve_responders` 按时段命中、mode 派生（1/≥2）、隐式 owner 组一致性、清除 owner（test_binding_group_repository.py 4 例）。
- [x] 9.2 归责策略单测：独占个人漏接 / 共享首响归属 + 团队漏接 / 团队 P50P90（test_attribution_strategy.py 4 例）。
- [x] 9.3 超时规约 + 时长聚合单测：`is_timeout` 边界、平均/中位数/P90、超时率、去重群数回复量、覆盖摘要按 mode 对账（test_attribution_strategy.py + test_chat_analysis_report_repository.py）。
- [x] 9.4 service 单测：配对打标（mode/assignment_time_slot/is_timeout）、首回复语义不变量（skip_llm 路径）。
- [x] 9.5 群摘要 upsert 单测：新群自动入 rooms、已存在刷新名不重复（test_room_repository.py 2 例）。
- [x] 9.6 API 集成测试：staff-timeliness 双轨 + mode 过滤、module-status、超时清单 is_timeout（test_chat_analysis_report_api.py + test_binding_groups_api.py）。
- [ ] 9.7 前端 vitest：折叠默认展开项、懒加载触发且不重复请求、独占/共享分块、时长展示。**测试已写 + vue-tsc 通过；需 node v22 在用户终端跑**（本 Claude bash 无 v22）。
- [ ] 9.8 后端全量 pytest（覆盖率 ≥70%）+ 前端全量 vitest + 重生成历史报告核对。**后端定向相关测试全绿（51+例）；全量套件部分集成测试依赖 LLM/Redis 在本环境慢/卡，需用户环境跑；前端 vitest 需 v22。**

## 10. 消息过滤（连续重复去重 + 麦擎咨询通知过滤）—— 后增需求

- [x] 10.1 连续重复消息爆发去重：同 `(sender_type, from_user, content)` 连续重复 ≥ 阈值（`CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD` 默认 5）整段丢弃，否则保留首条；`_dedup_bursts` + process_slot 接入 + 日志。
- [x] 10.2 【麦擎咨询】通知/广告标识过滤：字面包含 `【麦擎咨询】` 即整条丢弃，不进 LLM；`_is_notice_message`/`_drop_notice_messages` + process_slot 接入 + 日志（type=maiqing_consult_notice）。
- [x] 10.3 单测：`test_dedup_bursts_drops_large_run_keeps_small`、`test_drop_notice_messages_filters_maiqing_marker`（字面命中丢弃、括号内带空格/无括号不过滤）。
