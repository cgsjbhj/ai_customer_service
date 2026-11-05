# timeout-conversation-excel-export Specification

## Purpose
超时会话 Excel 导出：为聊天分析报告提供 `POST /chat-analysis/timeout-conversations/export` 接口，导出全部匹配的超时会话（不分页截断）为 xlsx（base64 内嵌于统一响应契约），前端提供「导出 Excel」按钮触发浏览器下载。

## Requirements

### Requirement: 导出接口

系统 SHALL 提供 `POST /chat-analysis/timeout-conversations/export` 接口，入参 `{report_date, time_slot, bucket_filter?}`（与列表接口一致），导出该报告时段**全部**匹配的超时会话（MUST NOT 分页截断），`bucket_filter` 非空时按分桶过滤。

响应 MUST 遵循统一 `{code, msg, data}` 契约：`data` 为 `{filename, content_base64}`，其中 content_base64 为 xlsx 文件字节的 base64 编码。接口 MUST 使用 openpyxl（已有依赖）生成 Excel，MUST NOT 引入新三方依赖或 StreamingResponse 特例。

#### Scenario: 导出全部行

- **WHEN** 某报告时段有 120 条超时会话，前端列表每页仅显示 10 条
- **THEN** 调用导出接口返回的 Excel 包含全部 120 行数据

#### Scenario: 按分桶过滤

- **WHEN** 调用导出接口传入 `bucket_filter=["unanswered"]`
- **THEN** Excel 仅包含未回复分桶的会话

#### Scenario: 报告不存在

- **WHEN** 指定日期/时段的报告不存在或无超时会话
- **THEN** 返回的 Excel 仅含表头、无数据行，接口仍返回 code=0

### Requirement: 导出列与格式化

Excel 列 MUST 与前端超时会话表格一致：群名、客户、问题、提问时间、回复人、等待时长、分桶。单元格 MUST 为格式化后的文本（与页面展示一致）：提问时间 `MM-DD HH:mm:ss`；回复人为「机器人」或员工名；等待时长为「未回复」/「<1分钟」/「X分钟」（向上取整）/「X时Y分」，MUST NOT 出现秒级粒度（如「X秒」「X分Y秒」）；分桶为中文标签（如「未回复」「>30分钟」）。首行 MUST 为表头。

#### Scenario: 列内容格式

- **WHEN** 一条会话等待 975 秒、回复人为员工「李四」、分桶 over_30
- **THEN** Excel 对应行等待时长为「17分钟」、回复人为「李四」、分桶为「>30分钟」

### Requirement: 前端导出按钮

前端「十一、超 15 分钟未回复会话」卡片 SHALL 提供「导出 Excel」按钮：点击调用导出接口，将 content_base64 解码为 Blob 并以 filename 触发浏览器下载；导出期间按钮显示 loading。下载逻辑 MUST 复用现有 Markdown 下载的 Blob/a.download 模式。

#### Scenario: 点击导出

- **WHEN** 用户点击「导出 Excel」
- **THEN** 浏览器开始下载名为 filename 的 xlsx 文件，内容与当前日期/时段匹配
