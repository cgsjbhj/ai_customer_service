# chat-report-section-export Specification

## Purpose

聊天分析报告全栏目导出：平台页通过后端统一导出端点按栏目生成 xlsx（含导出全部），分享页在免登录约束下提供客户端 CSV 导出（Excel 可直接打开）。

## Requirements

### Requirement: 统一栏目导出端点

系统 SHALL 提供统一的报告导出接口 `POST /chat-analysis/export`：入参含报告定位（日期/时段或月报月份）、module（栏目标识）与该栏目支持的筛选参数，为每个有数据的栏目生成 xlsx 工作簿；响应 SHALL 沿用既有导出范式（filename + content_base64，经标准 `{code,msg,data}` 包装）。支持的 module 集合 SHALL 覆盖平台页全部栏目（一览图 KPI、员工时效、群回复统计、超时会话清单、行为数据、需求分析清单、服务效果、产品问题、咨询量 TOP、实施纪要 minutes 及其月报子集）；月报模式 MUST NOT 支持仅日报存在的 LLM 栏目（纪要条目为纯算法解析、点评仅日报生成，日报与月报均支持该 module）。导出内容 SHALL 应用传入筛选条件，表头与页面展示列一致（含组、优先级、来源客户等列）；单元格文本 MUST 经既有非法字符清洗，文件名 SHALL 含报告日期/时段（或月份）与栏目名。

#### Scenario: 导出需求清单

- **WHEN** 对某日报请求 module=requirement 导出
- **THEN** 返回 xlsx，sheet 含组、客户问题汇总、提炼需求、优先级、模块、来源客户列，行序与页面一致

#### Scenario: 筛选参数生效

- **WHEN** 对 module=timeout 传入状态=未回复筛选导出
- **THEN** 导出文件仅含未回复会话行

#### Scenario: 月报不支持 LLM 栏目

- **WHEN** 对月报请求 module=requirement 导出
- **THEN** 接口返回业务错误提示该栏目月报不存在

#### Scenario: 月报导出纪要

- **WHEN** 对含纪要数据的月报请求 module=minutes 导出
- **THEN** 返回 xlsx 含整月纪要 sheet，行与月报页面条目一致

#### Scenario: 报告不存在

- **WHEN** 对不存在的报告定位请求导出
- **THEN** 接口返回业务错误提示

### Requirement: 导出全部

平台页 SHALL 提供「导出全部」能力：生成单个 xlsx 工作簿，每个有数据的栏目一个工作表（sheet 名为栏目名），无数据栏目跳过；至少一个栏目有数据时 MUST 成功返回，全部为空时返回业务错误提示。

#### Scenario: 导出全部多 sheet

- **WHEN** 用户对某日报点击「导出全部」
- **THEN** 下载单个 xlsx，内含该报告每个有数据栏目的独立 sheet

#### Scenario: 全空报告导出全部

- **WHEN** 报告所有栏目均无数据时点击「导出全部」
- **THEN** 提示无可导出内容，不生成文件

### Requirement: 平台页各栏目导出入口

平台页每个栏目 SHALL 提供导出按钮（导出当前栏目、应用当前筛选），页面级提供「导出全部」按钮；下载 SHALL 沿用既有前端范式（base64 解码为 Blob 后触发浏览器下载）。

#### Scenario: 栏目导出按钮

- **WHEN** 用户在某栏目点击「导出」
- **THEN** 浏览器下载该栏目 xlsx，文件含当前筛选结果

### Requirement: 分享页 CSV 导出

分享页每个栏目 SHALL 提供导出按钮：在浏览器端生成 CSV（带 UTF-8 BOM，Excel 可直接打开），内容为该栏目当前筛选条件下命中的**全部数据行**——行 MUST NOT 因不在客户端分页的当前页而被排除；页面级 SHALL 提供「导出全部」按钮，将各栏目 CSV 顺序合并为单个 CSV 文件（空行分隔各栏目），合并内容同样为各栏目筛选后全部数据行。分享页 MUST NOT 依赖后端鉴权接口完成导出。导出范围以分享页实际嵌入的数据集为上限（嵌入截断以外的数据不在页内，无法导出）。

#### Scenario: 分享页导出栏目

- **WHEN** 接收人在分享页点击某栏目「导出」
- **THEN** 浏览器下载该栏目 CSV，Excel 打开中文无乱码

#### Scenario: 分享页导出全部

- **WHEN** 接收人点击分享页「导出全部」
- **THEN** 下载单个合并 CSV，含全部有数据栏目

#### Scenario: 分享页筛选后导出

- **WHEN** 分享页某栏目已应用筛选后点击导出
- **THEN** CSV 含且仅含筛选命中的全部行

#### Scenario: 导出跨分页全量

- **WHEN** 分享页超时会话栏目共 180 条筛选命中数据、客户端分页每页 50 条且当前停在第 1 页，点击该栏目「导出」
- **THEN** CSV 含全部 180 行，而非仅当前页 50 行
