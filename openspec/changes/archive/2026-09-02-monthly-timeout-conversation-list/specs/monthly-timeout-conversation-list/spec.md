# 月度超时会话清单查询 / API / 导出 / 分享区块

## ADDED Requirements

### Requirement: 区间清单查询

仓储 SHALL 提供 `list_timeout_conversations_range(start_date, end_date, slots, page, page_size)` 与 `list_all_timeout_conversations_range(start_date, end_date, slots)`：过滤条件为「report_date 区间 + time_slot ∈ slots + 未删除 + (`is_timeout=True` 或 `reply_msgid IS NULL`)」，排序为 `reply_duration_seconds DESC NULLS LAST, id ASC`，与单日清单查询规则一致，仅日期维度从单日扩展为区间。

#### Scenario: 槽集合过滤

- **WHEN** 以 `slots=("day",)` 查询某月区间，月内 day/evening/night 三槽均有超时事件
- **THEN** 仅返回 day 槽事件，total 与返回条数口径一致

#### Scenario: 排序与分页

- **WHEN** 区间内存在多条超时与未回复事件
- **THEN** 已回复事件按等待时长降序排列，未回复排最后，分页行为与日报清单一致

### Requirement: 月度清单与导出 API

SHALL 提供 `POST /chat-analysis/monthly-timeout-conversations`（请求含 `report_month: "YYYY-MM"` 与分页参数，响应结构复用日报清单）与 `POST /chat-analysis/monthly-timeout-conversations/export`（全量导出）。月报不存在或未生成成功时 SHALL 返回 404 业务异常；`report_month` 非法时参数错误。导出 MUST 复用日报 `build_timeout_xlsx` 的列与格式化，文件名形如 `timeout_conversations_{YYYY-MM}_day.xlsx`。

#### Scenario: 分页清单

- **WHEN** 请求 `{"report_month": "2026-08", "page": 1, "page_size": 20}` 且当月 day 槽有 35 条超时/未回复
- **THEN** 返回 total=35 与前 20 条明细

#### Scenario: 月报未生成

- **WHEN** 请求的月份月报行不存在（或状态非 succeeded）
- **THEN** 返回 404 业务异常，不执行查询

#### Scenario: Excel 导出

- **WHEN** 请求导出 2026-08
- **THEN** 返回 xlsx（base64），表头与日报导出一致，含当月全部 day 槽超时/未回复明细

### Requirement: 月报分享页清单区块

月报（month 槽）分享页的超时会话清单区块 SHALL 以「月首日..月末日 + `("day",)`」区间查询填充，清单非空才渲染该区块（空则整块省略）；区块 SHALL 标注口径说明「仅统计白天(09:00-18:30)时段」。渲染版本常量 SHALL 升版，使升级前签发的月报分享链接按既有失效机制自动重渲染。日报（day/evening/night 槽）分享页行为 MUST NOT 改变。

#### Scenario: 月报分享页清单有数据

- **WHEN** 2026-08 月报分享页被签发，当月 day 槽存在超时事件
- **THEN** 清单区块展示这些事件并带口径说明，超出截断上限时展示截断标记

#### Scenario: 日报分享页不受影响

- **WHEN** 某日报（time_slot=day）分享页被签发
- **THEN** 清单仍按单日单槽查询渲染，无口径说明文案
