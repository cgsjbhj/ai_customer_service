# staff-timeliness-reporting Specification

## Purpose

员工时效分布：报告页紧随 KPI 一览图的第二个业务板块，覆盖摘要可对账，未匹配员工可见、未分配部门员工不纳入双轨统计，按负责模式（独占/共享）分轨统计。

## Requirements

### Requirement: 员工时效位于 KPI 后方
聊天分析报告页面 SHALL 将“员工时效分布”作为第二个业务板块展示，紧随 KPI 一览图；其余报告板块 SHALL 按展示顺序重新编号。

#### Scenario: 加载已生成报告
- **WHEN** 用户打开包含 KPI 和员工时效数据的报告详情
- **THEN** 页面先展示 KPI 一览图，随后展示员工时效分布，再展示行为数据及后续板块

### Requirement: 员工时效统计覆盖可对账

员工时效接口 SHALL 返回该日期及时段内全部配对事件的覆盖摘要，并按负责模式（`exclusive` / `shared`）分别给出覆盖计数：总事件数、已归属员工事件数、未匹配员工人工回复数、机器人回复数和未回复数；各分类计数之和 MUST 等于该模式总事件数；两模式之和 MUST 等于该时段事件总数。

#### Scenario: 独占与共享覆盖分别对账

- **WHEN** 报告时段内同时存在独占群已归属回复、共享群首响归属与团队漏接、机器人回复和未回复事件
- **THEN** 覆盖摘要分别返回 exclusive 与 shared 两组计数，各组之和等于该模式事件总数，两组之和等于该时段事件总数

### Requirement: 未匹配员工回复可见
系统 SHALL 将人工回复但未命中启用员工主数据的事件作为“未匹配员工”展示分组，而不是从员工时效统计中静默排除；每个分组项 MUST 显示可用的回复人标识及各时效桶计数。

#### Scenario: 回复人未配置为启用员工
- **WHEN** 一条人工回复消息的企微用户 ID 未命中未删除且启用的员工记录
- **THEN** 员工时效结果包含“未匹配员工”分组中的该回复人和对应时效桶计数

### Requirement: 未分配部门员工不纳入双轨统计

系统 SHALL 在员工时效分布（独占 / 共享双轨）聚合时丢弃没有部门归属（`department_id` 为空）的员工条目：独占轨不再产出「未分配部门」分组数据（`unassigned_department_staffs` 恒为空），共享轨个人首响贡献同样只保留有部门归属的员工。报告页与分享静态页 SHALL 不再渲染「未分配部门员工」区块。历史报告 JSON 中残留的未分配部门数据 MUST NOT 继续展示。

说明：「未匹配员工」分组（人工回复未命中启用员工主数据）属治理口径，SHALL 保持可见，不受本变更影响。

#### Scenario: 员工未配置部门

- **WHEN** 一条人工回复命中启用员工记录且其部门为空
- **THEN** 员工时效双轨结果不包含该员工的任何统计行，页面与分享页不出现「未分配部门员工」区块

#### Scenario: 仅有漏接的无部门员工

- **WHEN** 独占群某员工仅通过 `assigned_staff_id` 产生漏接统计且无部门快照
- **THEN** 该员工不出现在独占轨任何分组（含原「未分配部门」位置）

#### Scenario: 有部门员工不受影响

- **WHEN** 员工 A 归属部门"交付服务组"且在时段内产生回复
- **THEN** A 仍出现在独占/共享轨对应部门分组中，统计口径不变

#### Scenario: 未匹配员工仍可见

- **WHEN** 人工回复人企微 ID 未命中启用员工记录
- **THEN** 「未匹配回复人」治理表仍展示该回复人，不因部门过滤被移除

### Requirement: 空状态说明统计原因
员工时效板块 SHALL 在没有已归属员工记录或存在未覆盖事件时，显示覆盖摘要和对应原因说明；不得仅以“请配置员工及部门”笼统解释所有空状态。

#### Scenario: 仅存在机器人和未回复事件
- **WHEN** 选定时段没有已归属员工回复但存在机器人回复或未回复事件
- **THEN** 页面显示员工表为空，并显示机器人回复和未回复的覆盖计数及其不归属员工的说明

### Requirement: 员工时效按负责模式分轨并支持过滤

`/chat-analysis/staff-timeliness` SHALL 返回 `{ exclusive: {departments, coverage}, shared: {teams, individual_contrib, coverage}, unmatched_responders }`，并支持 `mode ∈ {exclusive, shared, all}`（默认 all）；非 all 时仅返回对应轨。独占组沿用按部门分组 + 时长统计；共享组提供团队分组 + 团队 KPI + 个人首响贡献。

#### Scenario: 默认返回双轨

- **WHEN** 调用 staff-timeliness 不传 mode
- **THEN** 响应同时包含 exclusive 与 shared 两轨及 unmatched_responders

#### Scenario: 按模式过滤

- **WHEN** 调用 staff-timeliness 传 mode=shared
- **THEN** 响应仅含 shared 轨（teams、individual_contrib、coverage）

### Requirement: 回复量为去重群数

员工时效中「回复量」SHALL 等于该员工在该时段有已回复回合的**去重 `roomid` 数**（群即客户，一个群只计一次），MUST NOT 按回合计。

#### Scenario: 同群多回合只计一次

- **WHEN** 员工 A 在群 G 回复了 3 个回合、在群 H 回复了 1 个回合
- **THEN** A 的回复量=2（群 G 与群 H 各计一次）

### Requirement: 发送消息量为时段全量消息并含跨窗边界回复

员工时效中「发送消息量」SHALL 等于该员工在该报告时段内 `sender_type=2` 的全部消息数（独立于配对回合），且 MUST 包含被本时段配对事件计为有效回复、但消息时间落在时段窗口之外（窗口边界跨接）的回复消息；即同一报告内「回复量(群) ≥ 1」的员工 MUST NOT 出现「发送消息量 = 0」。

#### Scenario: 含配对外消息

- **WHEN** 员工 A 在时段内共发出 20 条 sender_type=2 消息，其中仅 8 条落入配对回合
- **THEN** A 的发送消息量=20

#### Scenario: 跨窗边界回复计入消息量

- **WHEN** day 时段（09:00-18:30）内客户于 18:20 提问，员工 A 于 19:10（evening 窗口）回复并被 day 时段报告计为有效回复
- **THEN** day 时段报告中 A 的发送消息量包含该条 19:10 的回复消息（≥1）

### Requirement: 独占组个人归责

对 `responsibility_mode='exclusive'` 的事件，员工时效 SHALL 按实际回复人归属个人时长统计；独占群未回复事件 MUST 计为该群唯一值班人的个人漏接，MUST NOT 混入共享团队漏接。

#### Scenario: 独占群未回复计个人漏接

- **WHEN** 独占群 G 的客户问题无人回复
- **THEN** 该事件计入 exclusive 覆盖未回复数，不计入任何共享团队漏接

### Requirement: 共享组首响归属与团队协同漏接

对 `responsibility_mode='shared'` 的事件，员工时效 SHALL 将回合归属给首个值班回复人（首响归属，记个人首响贡献与时长统计）；共享群回合无人回复时 MUST 计为团队协同漏接，MUST NOT 摊派到个人。共享组 SHALL 提供团队级 KPI：首响时长 P50/P90、协同漏接数与协同漏接率（团队漏接/共享组总回合）。

#### Scenario: 共享群首响归属首个回复人

- **WHEN** 共享群 G（值班人 A、B）客户问题先由 B 回复
- **THEN** 该回合归属 B 的个人首响贡献，时长计入 B，A 不计该回合

#### Scenario: 共享群全员未回计团队漏接

- **WHEN** 共享群 G（值班人 A、B）客户问题 A、B 均未回复
- **THEN** 该回合计入 shared 团队协同漏接，不计 A 或 B 个人漏接，并计入团队漏接率
