# binding-group-assignment Specification

## Purpose
群-员工绑定组聚合根：班次、负责模式与配对口径均由 room_staff_assignments 数据驱动，取代群名前缀特殊分组配置。

## Requirements
### Requirement: 绑定组聚合根

系统 SHALL 以「绑定组」为权威聚合根表达「若干员工共同负责若干群的某个时段」：`binding_groups(name, time_slot, mode)` 聚合 `binding_group_members(group_id, staff_id)` 与 `binding_group_rooms(group_id, roomid)`。成员与群的增删 MUST 在同一事务内经聚合根完成，保证一致性。所有读写 MUST 经逻辑删除（`is_deleted`）与启停（`is_active`）过滤。

#### Scenario: 多人多群绑定组

- **WHEN** 运营创建绑定组「央厨值班组」（time_slot=day），成员 {A, B}，群 {G1, G2}
- **THEN** 生成 day 报告时 G1、G2 的有效值班人集合均为 {A, B}，两群均派生为 shared

#### Scenario: 单人单群即含 1 群 1 人的组

- **WHEN** 绑定组只含 1 名成员 A 与 1 个群 G
- **THEN** G 的有效值班人为 {A}，派生 responsibility_mode=exclusive

### Requirement: 班次由绑定组时段表达

`binding_groups.time_slot` 取值 MUST 为 `day` / `evening` / `all` 之一，表达该组值班时段；同一员工可在不同 `time_slot` 的多个组中同时值班。配对口径 MUST 按报告时段命中 `time_slot ∈ {报告时段, all}` 的组。`staffs.shift` 仅为展示标签，MUST NOT 参与配对判定。

#### Scenario: 跨班次员工

- **WHEN** 员工 A 在组 X(time_slot=day, 群 G1) 与组 Y(time_slot=evening, 群 G2)
- **THEN** day 报告 G1 命中 A、G2 不命中 A；evening 报告 G2 命中 A、G1 不命中 A

### Requirement: 负责模式派生或显式

系统 SHALL 按「群在报告时段命中的全部绑定组成员并集人数」派生负责模式：1 人=exclusive，≥2 人=shared。当组 `mode='auto'` 时按派生；组 `mode` 显式指定时 MUST 以显式值为准（覆盖派生）。

#### Scenario: 按并集人数派生

- **WHEN** 群 G 在 day 时段命中两个组，成员并集为 {A, B}
- **THEN** G 派生 responsibility_mode=shared

### Requirement: 配对口径数据驱动

`map_roomid_to_bound_responders(roomids, time_slot)` SHALL 经绑定组仓储返回 `roomid → (有效回复人 wx_user_id 集合, mode)`，MUST NOT 读取 `CHAT_ANALYSIS_SPECIAL_GROUP_*` 配置项；报告 service MUST NOT 感知绑定细节。无任何绑定组的群 MUST 不出现在口径结果中，其人工回复按未匹配回复人处理。

#### Scenario: 按报告时段过滤值班人

- **WHEN** 为 day 报告构建群 G 口径，G 命中组含成员 A(day)、B(evening)、C(all)
- **THEN** 有效回复人集合为 {A, C}，B 不在其中

### Requirement: 群负责人快捷入口生成隐式绑定组

设置 `rooms.owner` 的接口 SHALL 在事务内 upsert 一个隐式绑定组（`name='owner:{roomid}'`、`time_slot='all'`、`mode='exclusive'`、成员={owner}、群={roomid}）；清除 owner 时停用该隐式组。报告口径 MUST 只读 `binding_groups`，`rooms.owner_*` 仅作兼容/展示。

#### Scenario: 设置负责人即生成隐式组

- **WHEN** 运营在群 G 设置负责人为员工 A
- **THEN** 存在隐式绑定组覆盖 G、成员 {A}，day 与 evening 口径均命中 A，mode=exclusive

### Requirement: 回复事件快照负责模式与值班时段

系统 SHALL 在每条 `chat_analysis_reply_events` 落库时回填 `responsibility_mode` 与 `assignment_time_slot` 快照，使历史报告在绑定组后续变更后仍可复现归责。

#### Scenario: 打标随绑定快照

- **WHEN** 生成 day 报告时群 G 命中 shared 组，产生一条已回复事件
- **THEN** 该事件 `responsibility_mode='shared'`、`assignment_time_slot='day'`，后续修改绑定组不改变该历史事件字段
