## Why

9/14 日报「员工群回复统计」出现异常数据：GuanMaiKeFu3 回复量（群）=34 但发送消息总数=0。代码级根因已证实是**两列统计口径不一致**：

- 回复量（群）在 `_aggregate_group_reply_stats` 中基于**整天** `groups_raw` 聚合，无时段窗口过滤（三个时段报告里该列重复显示整天去重群数）；
- 发送消息总数在 `_compute_staff_message_counts` 中按**当前时段窗口**（+ 配对跨窗补计）计数。

当某员工（如夜间自动回复的客服机器人）的全部消息落在所查看时段窗口之外时，即出现「回复群 34 / 消息数 0」，违反 `_compute_staff_message_counts` 文档声明的不变式「回复量(群) ≥ 1 ⟹ 发送消息量 ≥ 1」。同时运营无法人工复核任何员工的统计数字对应的原始消息，异常只能靠翻代码排查。

**生产库实证（2026-09-15 直查 gmcs 库）**：GuanMaiKeFu3（麦苗·不私聊，值班机器人族）9/14 当日 225 条 sender_type=2 消息全部落在 evening（18:30-24:00，222 条）与 night（00:00-09:00，3 条）窗口，day 窗口 0 条；三槽报告的回复量（群）均显示整天口径 34，消息数分别为 day=0 / evening=213 / night=3。msgtime 均为健康毫秒时间戳，排除时间戳异常假设。同族机器人普遍存在「非值班槽消息数=0 + 整天回复群」（麦粒 night=0、麦子 evening=0、麦田 day=0）。

## What Changes

- **口径修复（后端）**：`_aggregate_group_reply_stats` 的回复量（群）聚合增加时段窗口过滤（与发送消息总数同一窗口 + 同一跨窗补计集合），保证同一份报告内两列基于同一消息集，不变式「回复群 ≥1 ⟹ 消息数 ≥1」成立。月报（month 槽）行为不变。历史已生成报告数据不回填（保持现状兼容渲染）。
- **新增明细下钻接口（后端）**：按报告日期 + 时段 + 员工企微id 查询该员工当日全部 sender_type=2 消息明细（群名、发生时间、所属时段、是否计入当前时段统计、内容预览），与统计使用完全相同的消息过滤管线（normalize → 通知过滤 → 爆发去重）与窗口口径，用于人工复核。
- **新增前端小窗（前端）**：「员工群回复统计」每行新增按钮，点击弹出可上下滚动的小窗列表（弹窗），展示上述明细，标题含员工名与当前时段。

## Capabilities

### New Capabilities
- `staff-reply-message-drilldown`: 员工群回复统计行级消息明细下钻 —— 后端按日期/时段/企微id 返回被统计消息明细（复用统计口径），前端小窗滚动列表人工复核。

### Modified Capabilities
- `staff-group-reply-stats`: 「全群口径回复量聚合」需求的去重群数统计从整天口径改为与「发送消息总数统计」同时段窗口口径（含跨窗边界补计），并新增两列一致性不变式；查询接口、部门分组、分享页渲染行为不变。

## Impact

- **后端**
  - `app/services/chat_analysis_report.py`：`_aggregate_group_reply_stats` 增加窗口参数；新增明细查询方法（复用 `_load_group_records` / `_build_groups_raw` / `_slot_window_ms` / 配对事件 msgid 集合）
  - `app/schemas/chat_analysis_report.py`：新增明细请求/响应模型
  - `app/api/endpoints/chat_analysis_report.py`：新增 POST 端点（路由经 `router.py` 自动聚合，`urls.py` 无需改动）
  - `app/services/chat_analysis_monthly.py`：月报调用点传参适配（行为不变）+ 对应性核对兼容
- **前端**
  - `src/views/chat-analysis/ChatAnalysisView.vue`：员工群回复统计表新增操作列按钮 + 弹窗列表
  - `src/api/modules/chat-analysis-report.ts`：新增明细接口封装
- **测试**：backend pytest（口径一致性单测 + 明细接口集成测试）、frontend vitest（弹窗组件/API 封装）
- **不涉及**：分享页静态 HTML（消费同一 JSON，自动一致）、数据库结构（无迁移）、LLM 调用链路
