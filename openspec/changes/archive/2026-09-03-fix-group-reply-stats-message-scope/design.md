# Design: fix-group-reply-stats-message-scope

## Context

「员工群回复统计」当前实现在 `_aggregate_group_reply_stats`（`backend/app/services/chat_analysis_report.py`）：按回复人聚合**配对事件**（`replied_room_count = 去重 roomid`），groups 参数仅用于未匹配回复人姓名兜底。事件在 `_build_events` 生成时经 `chat_analysis_pairing._is_valid_reply` 过滤：绑定群只认绑定集合内员工回复、非绑定员工回复被丢弃、unanswered 吸收后续全部客户提问。因此本栏虽号称"全群口径"，实际继承了员工时效的绑定考核口径。

日报调用：`_aggregate_group_reply_stats(attribution_events, message_count_by_wx, groups_raw, distinct_by_day=False)`。
月报调用：`_aggregate_group_reply_stats(attribution_events, all_counts, month_groups, distinct_by_day=True)`；`month_groups` 为整月过滤后（normalize → 通知过滤 → 爆发去重）的 `(roomid, room_name, msgs)` 扁平列表，**不含日期**。

上一变更（fix-monthly-group-reply-count）已落地群·日口径与展示标注；本变更换数据源，群·日语义保留。

## Goals / Non-Goals

**Goals**

1. 回复量 = 发送消息口径：A 员工在 A 群发过消息（过滤后 sender_type=2）即计入；月报按群·日（msgtime 上海时区日期 × roomid 去重累加）。
2. 统计覆盖所有发言员工：不依赖配对事件、不受绑定过滤影响。
3. 员工信息（姓名/部门）有确定来源：在职员工主数据（wx → staff）优先，消息昵称兜底，再兜底 "-"。
4. 发送消息总数口径不变；员工时效分布/未匹配表不动。
5. 日报与月报共用同一聚合实现，仅 `distinct_by_day` 区分。

**Non-Goals**

- 不改员工时效分布双轨与未匹配回复人表（维持配对事件口径 + 群·日）。
- 不改消息量重放、`_check_daily_correspondence` 核对逻辑（仅核对 message_count）。
- 不限制统计人群（如仅客服岗）——范围扩大是本次明确诉求，后续如需收敛另立变更。
- 不迁移历史报告存量 JSON（重跑刷新）。

## Decisions

### D1: 数据源从配对事件改为过滤后群消息，函数重写保留函数名

`_aggregate_group_reply_stats` 签名调整为：

```
(messages_groups, message_count_by_wx, distinct_by_day=False)
```

- `messages_groups`：既有 `List[Tuple[roomid, room_name, msgs]]`（日报 `groups_raw` / 月报 `month_groups`），与消息量计数使用同一份过滤后消息，天然对齐。
- 逻辑：遍历全部消息，`sender_type == 2` 且 `from_user` 非空 → 员工；去重键 `distinct_by_day ? (msgtime→CST 日期, roomid) : roomid`。
- 删除 events 参数（不再消费事件）；函数名与返回结构（items 字段、排序）保留，接口契约不变。

**Alternative considered**：保留事件口径并让 `_build_events` 双轨落库全群事件——需动事件表结构与核对逻辑，影响面大，弃用。

### D2: 群·日的日期取消息 msgtime（上海时区），不依赖外层日期结构

月报 `month_groups` 为扁平无日期结构；消息自带 `msgtime`，按 `CST` 转日期后与 roomid 组合去重。优点：日报/月报传参结构统一、无需改 `_replay_month_message_counts` 的收集结构；与消息量计数（同样基于 msgtime 窗口）口径一致。跨自然日槽边界（evening 23:59 发的消息）归其真实日期。

### D3: 员工姓名/部门改从在职员工主数据匹配

事件快照不再可用，员工维度信息改为：函数内部经 `StaffRepository.map_active_by_wx_user_ids`（与 `_build_events` 同款查询）取 wx → staff（name/department_id）；未匹配者部门为空（渲染端归"未分配部门"），姓名用消息 `from_user_name` 兜底、再兜底 "-"。部门名经 `_map_department_names` 取生成时刻快照。

### D4: 发送消息总数沿用既有实现

`message_count_by_wx`（日报：时段窗口 ∪ 该槽事件 reply_msgid；月报：逐日逐槽重放求和）不变。用户诉求"发送消息总数是所有群的消息总数"与现口径一致（全群、全月）。

### D5: 展示文案更新，列标题保留

- 列标题保留「回复量(群)」/「回复量(群·日)」（字段名/接口不变，用户仍称"回复量"）。
- 区块口径注记更新为："员工在群发送过消息即计入回复量"+（月报）"每个自然日每个群记 1 次，整月累加"。
- 分享 HTML `_MONTHLY_ROOM_SCOPE_NOTE` 及 `_section_group_reply`/`_section_staff` 的注记：**仅群回复统计区块**改文案；员工时效区块注记保持（其口径未变）。

### D6: 历史数据刷新

日报/月报存量 JSON 为事件口径，需重跑：月报 `run_chat_analysis_monthly.py --month YYYY-MM --clear`；涉及核对抽查的日报按需 `process_slot` 重生成。汤力 2026-08 验证预期：回复量 9、发送消息总数 17。

## Risks / Trade-offs

- **统计人群扩大**：所有发言员工进入统计（含领导/协作部门）。部门分组与排序可自然消化；运营如反馈噪音，后续可加人群过滤配置。
- **数字变化幅度大**：回复量普遍上升（含非"回复客户"的发言群日）。口径注记已说明，上线时同步周知。
- **员工主数据依赖**：未维护员工档案的发言者归"未分配部门"，与既有治理路径一致（绑定维护提示）。
- **msgtime 缺失消息**：`msgtime` 为 0 的异常消息会归到 1970-01-01 日期键，量级可忽略（normalize 阶段已剔除非法消息）。

## Migration Plan

1. 聚合改造 + 文案更新 + 测试全绿后合入。
2. 重跑 2026-08 月报（--clear），抽查：汤力回复量 = 9 / 发送消息总数 = 17；此前事件口径下 =1 的个案恢复真实活跃度。
3. 月报分享页因 `_RENDER_VERSION` 已是 v5，若本次再改注记文案需同步 bump 至 v6。

## Open Questions

- 无（口径与范围已由需求方确认：发送消息即计入、不限人群）。
