# Spec Delta

## MODIFIED Requirements

### Requirement: 统一栏目导出端点

系统 SHALL 提供统一的报告导出接口 `POST /chat-analysis/export`：入参含报告定位（日期/时段或月报月份）、module（栏目标识）与该栏目支持的筛选参数，为每个有数据的栏目生成 xlsx 工作簿；响应 SHALL 沿用既有导出范式（filename + content_base64，经标准 `{code,msg,data}` 包装）。支持的 module 集合 SHALL 覆盖平台页全部栏目（一览图 KPI、员工时效、群回复统计、超时会话清单、行为数据、需求分析清单、诉求内容分析、服务效果、产品问题、咨询量 TOP 及其月报子集）；月报模式 MUST NOT 支持仅日报存在的 LLM 栏目。导出内容 SHALL 应用传入筛选条件，表头与页面展示列一致（需求清单含组、优先级、来源客户等列；诉求内容分析含组别、诉求分类、标题、明细、来源客户列）；单元格文本 MUST 经既有非法字符清洗，文件名 SHALL 含报告日期/时段（或月份）与栏目名。

#### Scenario: 导出需求清单

- **WHEN** 对某日报请求 module=requirement 导出
- **THEN** 返回 xlsx，sheet 含组、客户问题汇总、提炼需求、优先级、模块、来源客户列，行序与页面一致

#### Scenario: 导出诉求内容分析

- **WHEN** 对某日报请求 module=demand 且已选组别/分类筛选导出
- **THEN** 返回 xlsx，sheet 含组别、诉求分类（中文）、诉求标题、说明、来源客户列，行序与页面一致且仅含筛选后可见行

#### Scenario: 筛选参数生效

- **WHEN** 对 module=timeout 传入状态=未回复筛选导出
- **THEN** 导出文件仅含未回复会话行

#### Scenario: 月报不支持 LLM 栏目

- **WHEN** 对月报请求 module=requirement 或 module=demand 导出
- **THEN** 接口返回业务错误提示该栏目月报不存在

#### Scenario: 报告不存在

- **WHEN** 对不存在的报告定位请求导出
- **THEN** 接口返回业务错误提示
