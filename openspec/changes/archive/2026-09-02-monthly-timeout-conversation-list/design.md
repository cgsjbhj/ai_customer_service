# 技术设计：月报超时会话清单（仅 day 时段）+ Excel 导出

## 1. 背景与现状

日报超时清单链路（目标行为的参照）：

```
POST /chat-analysis/timeout-conversations        → repo.list_timeout_conversations(date, slot, page, size)
POST /chat-analysis/timeout-conversations/export → export_timeout_conversations → list_all_timeout_conversations → build_timeout_xlsx
分享页                                            → _build_share_context → list_all_timeout_conversations（_MAX_TIMEOUT_ITEMS 截断）
```

查询规则（「与日报相同」即此口径）：

```python
conditions = [
    report_date == X, time_slot == S, is_deleted == 0,
    or_(is_timeout.is_(True), reply_msgid.is_(None)),   # 纯时长口径：超时或未回复
]
order_by(reply_duration_seconds.desc().nulls_last(), id.asc())
```

月报现状缺口：

- `_build_share_context`（chat_report_share_service.py:107）对 month 槽报告调 `list_all_timeout_conversations(month_end, "month")`——事件表不存在 time_slot=month 的行，**清单恒空**
- 无月度区间清单/导出 API；月报事件聚合（`list_month_events`）只服务统计不服务明细

## 2. 方案

### 2.1 仓储：区间清单查询

`ChatAnalysisReportRepository` 新增两个方法（复用 `_range_conds`）：

```python
async def list_timeout_conversations_range(
    self, start_date: date, end_date: date, slots: Tuple[str, ...], page: int = 1, page_size: int = 20
) -> Tuple[List[ChatAnalysisReplyEvent], int]

async def list_all_timeout_conversations_range(
    self, start_date: date, end_date: date, slots: Tuple[str, ...]
) -> List[ChatAnalysisReplyEvent]
```

- 过滤：`_range_conds(start, end, slots)` + `or_(is_timeout, reply_msgid IS NULL)`——与单日版逐条一致
- 排序：`reply_duration_seconds DESC NULLS LAST, id ASC`（与单日版一致；id 单调含日期语义，同等待时长下自然按时间近似排序）
- 月报调用取 `slots=("day",)`、区间 = 月首日..月末日

### 2.2 API 端点（POST-only）

```
POST /chat-analysis/monthly-timeout-conversations          # 分页清单
  req : {"report_month": "YYYY-MM", "page": 1, "page_size": 20}
  resp: 复用 TimeoutConversationsResponse（items + total）
POST /chat-analysis/monthly-timeout-conversations/export   # 全量导出
  req : {"report_month": "YYYY-MM"}
  resp: 复用日报导出端点的 (filename, content_base64) 结构
```

- `report_month` 解析：`YYYY-MM` → 月首日/末日；月报行不存在或未成功时抛 `AppException(NOT_FOUND)`（与分享签发同语义）
- schema 新增 `MonthlyTimeoutConversationsRequest{report_month, page, page_size}` / `MonthlyTimeoutExportRequest{report_month}`（放 `app/schemas/chat_analysis_report.py`，复用既有响应模型）
- 校验复用 pydantic（report_month 正则/解析失败即参数错误）

### 2.3 Excel 导出

`chat_analysis_export.py` 新增：

```python
async def export_monthly_timeout_conversations(db, report_month: str) -> Tuple[str, str]:
    # 月区间 + ("day",) 全量 → build_timeout_xlsx(events)
    # filename = timeout_conversations_{YYYY-MM}_day.xlsx
```

- **列与格式化完全复用 `build_timeout_xlsx`**（群名/客户/问题/提问时间/回复人/等待时长/是否超时）；「提问时间」格式 `MM-DD HH:mm:ss`，同月内足以区分日期，不加日期列
- 量级评估：月事件 4 万级，day 槽超时+未回复子集远小于之，全量导出无压力

### 2.4 月报分享页修复（后端渲染，即刻可见）

`_build_share_context` 增加 month 槽分支：

```python
if time_slot == MONTH_SLOT:
    month_start = report_date.replace(day=1)
    events = await self.report_repo.list_all_timeout_conversations_range(month_start, report_date, ("day",))
else:
    events = await self.report_repo.list_all_timeout_conversations(report_date, time_slot)
```

- 月报清单**非空才挂 timeout 模块**（空则 None 整块省略，与日报空模块口径一致）；不再依赖 `has_timeout`（其统计 day+evening，与 day-only 清单口径不同）
- `_RENDER_VERSION` +1：月报旧分享链接命中「渲染版本落后」分支自动失效重渲染（既有机制，无需额外迁移）
- `chat_report_share_html._section_timeout` 区块在月报页加口径副标题「仅统计白天(09:00-18:30)时段」：渲染函数增加可选说明文案（由 modules["timeout"] 附带 `scope_note` 字段驱动，日报不带该字段则不渲染，行为不变）

### 2.5 不改动项（明确）

- 月报聚合任务 `process_month` 不动：清单实时查询，不落库、不加 JSON 列、不加 LLM
- 月报 overview KPI（超时数含 day+evening）不动：清单条数与 KPI 数 intentionally 不一致（需求只要 day 清单）；若运营后续要 KPI 拆槽另立变更
- `TIME_SLOTS` / 配对窗口 / 超时阈值 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 均不涉及（清单消费已落库事件的 is_timeout 标记）

## 3. 测试

- 单测（repo）：区间查询槽过滤（仅 day 命中）、跨日聚合、超时/未回复过滤、分页与排序与单日版一致
- 单测（导出）：`export_monthly_timeout_conversations` 文件名、xlsx 可解析、复用表头；空清单导出仅表头
- 集成（API）：两新端点正向 + 参数错误 + 月报未生成 404；响应结构与日报清单一致
- 单测（分享）：month 槽上下文走区间查询且仅 day、空清单省略模块、`_RENDER_VERSION` 升版、scope_note 渲染
- 既有回归：`test_chat_analysis_report_api.py` / `test_chat_report_share_service.py` / `test_report_share_page.py` 全过

## 4. 风险

- 月度清单条数上限：极端月份 day 槽超时+未回复可能上千条——分页端点无虞；分享页有 `_MAX_TIMEOUT_ITEMS` 截断标记；Excel 全量导出为设计目标（用户要全量）
- 前端月报页栏目 UI 与导出按钮不在本变更（红线隔离），API 就绪后由前端变更接入；分享页先见效
- `_RENDER_VERSION` 升版会使全部存量分享 token 失效重渲染（既有机制行为，COS 会产生新文件、旧文件按过期清理），仅此一次
