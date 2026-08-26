## MODIFIED Requirements

### Requirement: 报告模块折叠展示

聊天分析报告页 SHALL 使用折叠面板（`NCollapse` / `NCollapseItem`）展示各报告模块，默认仅「一览图 KPI」展开，其余模块默认收起；用户可独立展开/收起任意模块。模块顺序与现有业务编号保持一致。报告模块集合 MUST NOT 包含「客户情绪分析」「社群风险」「客户分层画像」。

#### Scenario: 首屏默认展开一览图

- **WHEN** 用户打开已生成报告的详情页
- **THEN** 「一览图 KPI」折叠项默认展开，员工时效、行为数据、诉求、服务效果、产品问题、咨询量 TOP、超时会话等折叠项默认收起，页面不存在情绪、风险、客户分层折叠项

#### Scenario: 独立展开任意模块

- **WHEN** 用户点击「服务效果分析」折叠项
- **THEN** 该项展开并展示数据，其余折叠项状态不受影响

### Requirement: 模块状态信号接口

系统 SHALL 提供 `POST /chat-analysis/module-status`，按 `(report_date, time_slot)` 返回各报告模块（overview/behavior/staff-timeliness/customer-volume/demand/service-quality/product-issues/timeout）是否有非空数据；前端 SHALL 据此标识哪些折叠项有数据，对无数据模块展示空态而非发起业务请求。响应 MUST NOT 包含 sentiment / risk / segmentation 字段。

#### Scenario: 返回各模块非空标记

- **WHEN** 调用 module-status 查询某已生成报告
- **THEN** 响应返回每个剩余模块的布尔非空标记，timeout 标记反映是否存在超时或未回复记录

#### Scenario: 无数据模块不发起业务请求

- **WHEN** module-status 标记「产品问题」无数据
- **THEN** 前端在产品问题折叠项直接展示空态，展开时也不调用产品问题接口

## REMOVED Requirements

### Requirement: 情绪 / 风险 / 客户分层报告模块

**Reason**: 三个板块业务价值低且 LLM 分析 token 消耗高，随本次变更全链路移除（LLM 分析维度、`/chat-analysis/sentiment`、`/chat-analysis/risk`、`/chat-analysis/segmentation` 端点、前端板块一并删除）。

**Migration**: 数据库列保留不删，历史数据静默不可见；如需恢复，还原代码即可（revert 本变更），历史数据仍完整。新报告 Markdown 章节连续重编号，历史报告内容不重算。
