# 设计：凌晨时段（night 00:00-09:00）

## Context

报告时段是纯字符串维度（无枚举校验），窗口由 `TIME_SLOTS: Dict[str, Tuple[int,int,int,int]]` 常量定义，`_slot_window_ms` 换算为毫秒区间，配对（`chat_analysis_pairing.py` 内存比较）与员工发消息量统计按 `[slot_start_ms, slot_end_ms)` 左闭右开过滤。`extend-evening-slot-to-midnight` 变更已验证"加常量即可扩展窗口"的路径；本次是新增一个时段值，并同步打通绑定组值班时段。

## Goals / Non-Goals

**Goals**

- 凌晨 00:00-09:00 的配对事件（回合、时效、超时、漏接）独立成报告时段可查询。
- 绑定组可配置 night 值班，凌晨时段员工归属可精细化。
- 每日 03:00 定时任务自动生成前一日 night 报告。

**Non-Goals**

- 不改 LLM 六维分析 / 行为分析的消息切片方式（仍全天消息，三时段报告内容一致，与现状相同）。
- 不改 `_slot_window_ms` 跨日归属逻辑。
- 不回溯历史日期（按需手动补跑）。
- 不恢复企微推送（现状注释停用）。

## Decisions

### D1：凌晨消息归当天报告

8月14日 00:00-09:00 → 8月14日 报告的 `night` 时段。03:00 定时任务跑前一日时，前一日 00:00-09:00 数据早已完整，无数据滞后问题。

- **Alternative considered**：归前一日晚间的延续（8月14日凌晨 → 8月13日报告）。需要 `_slot_window_ms` 跨日前移一天，且 8月13日报告必须等到 8月14日 09:00 后才完整，破坏"03:00 一次生成全天"的节奏，复杂度高，被产品决策否决。

### D2：时段值命名 `night`

与行为分析内部分桶的 `night`(0-6) 处于不同命名空间（slot_distribution JSON key vs time_slot 列），不冲突。`SLOT_LABELS["night"] = "凌晨(00:00-09:00)"`。

- **Alternative considered**：`dawn` / `overnight`。`night` 与绑定组值班语义对齐更直观。

### D3：`_slot_window_ms` 无需改动

`night` 窗口 `(0, 0, 9, 0)` 走常规分支（仅 `eh == 24` 需特判为次日 00:00，已有的逻辑 night 不涉及）。

### D4：绑定组 night 值班 = 纯选项扩展

`resolve_responders` 用 `time_slot.in_([slot, 'all'])` 匹配，新增 night 后自动生效；只改模型/Schema 描述与前端选项。无匹配 night 值班且无 all 的绑定组，凌晨时段回复人解析为空 → 计入未匹配/漏接，属预期行为（提示管理员配置）。

### D5：定时任务零改动

`process_date` 默认遍历 `list(TIME_SLOTS.keys())`，加常量后自动包含 night。

### D6：Markdown 下载文件名

现有规则 `slot_suffix = "" if day else f"_{slot}"`，night 报告自动得到 `_night` 后缀，无需改动。

## Risks / Trade-offs

- **三时段报告 LLM 内容重复**：night 报告的诉求/情绪/风险等模块与 day/evening 完全相同（全天消息），可能让使用者困惑。缓解：本变更接受现状，后续如需按时段切片再单独立项。
- **绑定组未配 night/all 的群凌晨归属缺失**：表现为未匹配回复人增多，属可观测、可修复（配值班）的软降级。
- **历史日期前端下拉自动多出凌晨选项？** 不会——下拉只展示 `/chat-analysis/dates` 返回的有数据时段，历史日期无 night 记录则不显示。

## Migration Plan

1. 部署代码（无 DB 迁移）。
2. 次日 03:00 定时任务自动生成 night 报告；或对指定日期手动补跑 `python scripts/run_chat_analysis_report.py --date YYYY-MM-DD --slot night`。
3. 管理员在绑定组管理页为凌晨值班的群配置 night 时段（可选）。

## Open Questions

（无）
