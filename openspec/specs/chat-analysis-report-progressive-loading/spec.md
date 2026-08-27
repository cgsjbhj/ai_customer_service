# chat-analysis-report-progressive-loading Specification

## Purpose

聊天分析报告页的渐进加载交互：折叠面板展示、按需懒加载、模块状态信号接口与员工时效/超时清单的时长展示口径。

## Requirements

### Requirement: 报告模块折叠展示

聊天分析报告页 SHALL 使用折叠面板（`NCollapse` / `NCollapseItem`）展示各报告模块，默认仅「一览图 KPI」展开，其余模块默认收起；用户可独立展开/收起任意模块。模块顺序与现有业务编号保持一致。报告模块集合 MUST NOT 包含「客户情绪分析」「社群风险」「客户分层画像」。

#### Scenario: 首屏默认展开一览图

- **WHEN** 用户打开已生成报告的详情页
- **THEN** 「一览图 KPI」折叠项默认展开，员工时效、行为数据、诉求、服务效果、产品问题、咨询量 TOP、超时会话等折叠项默认收起，页面不存在情绪、风险、客户分层折叠项

#### Scenario: 独立展开任意模块

- **WHEN** 用户点击「服务效果分析」折叠项
- **THEN** 该项展开并展示数据，其余折叠项状态不受影响

### Requirement: 模块按需懒加载

报告页 SHALL 在折叠项由收起变为展开时才请求对应模块数据，且对已加载模块命中缓存不重复请求；进页面时 SHALL 仅请求一览图与模块状态信号，MUST NOT 一次性并发请求全部模块。切换日期/时段时 SHALL 清空模块缓存。

#### Scenario: 展开触发加载且缓存

- **WHEN** 用户首次展开「诉求内容分析」折叠项
- **THEN** 触发诉求接口请求并渲染；随后收起再展开该模块时不重复请求

#### Scenario: 切换日期清空缓存

- **WHEN** 用户切换报告日期或时段
- **THEN** 清空各模块缓存，仅重新请求一览图与模块状态信号，其余按折叠状态按需加载

### Requirement: 模块状态信号接口

系统 SHALL 提供 `POST /chat-analysis/module-status`，按 `(report_date, time_slot)` 返回各报告模块（overview/behavior/staff-timeliness/customer-volume/demand/service-quality/product-issues/timeout）是否有非空数据；前端 SHALL 据此标识哪些折叠项有数据，对无数据模块展示空态而非发起业务请求。响应 MUST NOT 包含 sentiment / risk / segmentation 字段。

#### Scenario: 返回各模块非空标记

- **WHEN** 调用 module-status 查询某已生成报告
- **THEN** 响应返回每个剩余模块的布尔非空标记，timeout 标记反映是否存在超时或未回复记录

#### Scenario: 无数据模块不发起业务请求

- **WHEN** module-status 标记「产品问题」无数据
- **THEN** 前端在产品问题折叠项直接展示空态，展开时也不调用产品问题接口

### Requirement: 员工时效与超时清单采用时长展示

员工时效折叠项 SHALL 按「独占 / 共享」分块展示时长统计（平均/中位数/P90 等待、超时数、超时率、未回复、去重群数回复量、发送消息量），MUST NOT 展示 6 分桶列；超时会话清单 SHALL 展示等待时长与是否超时。

#### Scenario: 员工时效无分桶列

- **WHEN** 用户展开员工时效折叠项
- **THEN** 表格列含回复量(去重群数)、发送消息量、平均等待、P90、超时数、超时率、未回复，无 under_1/1_5 等分桶列
