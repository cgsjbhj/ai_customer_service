# 月报超时会话清单栏目

## ADDED Requirements

### Requirement: 月报超时会话清单栏目（仅白天时段）

月报 SHALL 提供「超时会话清单」栏目：数据为该月全部 `time_slot=day`（白天 09:00-18:30）的配对事件中满足 `is_timeout=True` 或未回复（`reply_msgid IS NULL`）的明细，过滤与排序规则与日报超时会话清单一致；清单为实时查询（不落库、不调用 LLM）。清单条数与月报 KPI 超时数 MUST 允许不一致（KPI 统计 day+evening 两槽，清单仅 day 槽）。

#### Scenario: 仅统计白天时段

- **WHEN** 某日 19:00（evening 槽）存在一条超时事件、白天槽无超时
- **THEN** 当月月报超时会话清单为空，月报 KPI 超时数仍计 1

#### Scenario: 规则与日报一致

- **WHEN** 白天槽存在超时与未回复事件各若干
- **THEN** 月度清单包含两者，按等待时长降序（未回复排最后），列与日报清单一致
