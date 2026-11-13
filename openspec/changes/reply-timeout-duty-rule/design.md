# Design

## Context

见 proposal.md「Why」。现状：规则引擎 `resolve_tiers` 只对绑定并集内负责人逐人解析；值班号（GuanMaiKeFu1~5）绑定 0 个群，故「值班号规则」空转。`_in_schedule` 存在两缺陷：跨零点（start > end）时 `start <= hhmm <= end` 恒假；`route_and_push_v2` 传入的 `now_dt` 为 UTC，与北京时间时段语义错位 8 小时。规则与时段全量存于 `system_configs.reply_timeout.rules`（JSON），无 DDL；事件复用 `reply_timeout_events`。

## Goals / Non-Goals

**Goals**
- 值班规则：绑定外提醒对象路由 + 时段限定 + （回合 × 值班对象）once 语义
- 生效时段语义修正：跨零点、北京时间为全体规则（普通规则一并受益）
- 控制中心全自定义编辑（类型/时段/值班对象），无内置预设

**Non-Goals**
- 不改回合状态机 Lua（`ru:` 按人标记语义直接复用，值班对象即"人"）
- 不改事件表结构与推送通道（企微应用聚合 + 管理群 digest 沿用）
- 不做按群覆盖阈值（`room_overrides` 仍为预留）
- 不扩大提醒范围到无绑定群（口径不变：提醒范围=有绑定人的群）

## Decisions

### D1. 值班规则建模为规则数组的 `type` 判别字段，而非独立配置键

`reply_timeout.rules` 每条增加 `type: "normal" | "duty"`（缺省 normal，兼容存量数据）。值班规则字段：`{name, type, threshold_seconds, room_keyword?, schedule?, notify_wx_ids}`。
**理由**：独立键（如 `reply_timeout.duty_rules`）会让"按人取最小阈值""时段判定""校验"逻辑分叉两套；同数组复用现有校验/热生效/CRUD 链路，前端一个编辑器一套表单。
**替代方案**：把值班号塞进某个群的绑定（数据造假）——被否：污染绑定主数据，绑定另有报表/统计口径。

### D2. 值班判定在 `route_and_push_v2` 回合循环内联展开，不进 `resolve_tiers`

`resolve_tiers(room_name, bound_staff, rules, now, default)` 保持纯函数语义不变（绑定人档位）。新增纯函数 `resolve_duty(room_name, rules, now) -> List[DutyTier]`（时段+关键词过滤后的值班规则列表，每条含 threshold/rule_name/notify_wx_ids）。回合循环内：绑定人照旧逐人判档推送；再对每个命中的 DutyTier，对 `notify_wx_ids` 中未在 `turn.reminded_wx` 的对象判 `waited >= threshold` → 聚合推送 + `mark_person_reminded(wx)` + 事件落库（`staff_wx_id=值班对象wx, rule_name=值班规则名`）。
**理由**：值班对象以"人"的身份进 `ru:` 标记，天然获得（回合 × 人）once 与重启幂等；`all_done` 判定把值班对象纳入即可让回合保留至值班对象也提醒完。
**替代方案**：值班规则独立扫描任务——被否：两个每分钟任务竞争同一 zset，需另行处理取出/标记竞态。

### D3. 时段判定重写为「北京时间的星期 + 分钟数比较」

`_in_schedule(rule, now)` 改为：`now` 先转 `Asia/Shanghai`；无 schedule → True；`weekdays` 非空时按**窗口起始日**的星期过滤；跨零点判定用当日分钟数 `m = hh*60+mm`：`start<=end` 时 `start_m <= m <= end_m`，`start>end` 时 `m >= start_m or m <= end_m`（此时星期取「今天在窗口内」或「昨天在窗口内且 m <= end_m」两种归属，实现上：命中当日起始窗口 OR 命中昨日跨来的窗口尾段）。
**理由**：分钟整数比较避免字符串比较的跨零点死区；星期按起始日归属使「周五 18:30–次日09:00」自然覆盖周六清晨，与用户直觉一致。`resolve_tiers`/`resolve_duty` 的 `now` 参数由调用方统一传北京时间（`zoneinfo.ZoneInfo("Asia/Shanghai")`），扫描任务构造处一并修正。

### D4. 扫描取回合窗口的最小阈值需纳入值班规则

`scan_task` 现按 `min(全局阈值, 普通规则阈值)` 计算 `min_ms` 传给 Lua。值班规则阈值必须参与该 min——否则值班阈值 < 全局时，回合要到更晚才被取出，值班提醒系统性延迟。计算改为遍历全部规则（不分类型）。

### D5. 前端表单按类型条件渲染，时段组件轻量自研

ConsoleView 规则行内：类型 Select（普通/值班）→ 条件渲染负责人多选或值班对象多选（同一 StaffMultiSelect 组件复用）；时段编辑 = NCheckbox 组（周一~周日 + 工作日/周末/每天快捷键）+ 两个 NTimePicker（HH:MM）。起>止时行内提示「跨至次日」。
**理由**：组件库已有全部原料，不引入新依赖；值班对象选择器复用在职员工数据源（值班号已在 staffs 表）。

## Risks / Trade-offs

- [值班对象同时是某群绑定人] → 同一回合同一人可能同时命中普通档与值班档：推送聚合按接收人合并天然去重为一条消息；`ru:` 标记同人，先到先标记，第二次判 `wx in reminded_wx` 跳过，事件仅落先命中的一条（可接受，rule_name 取先命中规则）。
- [时段跨天星期归属与用户理解偏差] → 编辑器明示「跨至次日」+ 时段摘要展示（如 周一~周五 18:30–次日09:00）；spec 场景已固化语义。
- [规则集增大后每轮全量解析] → 每轮纯函数解析 O(规则数 × 回合数)，量级（规则 <100，回合 ≤200）可忽略；不缓存。
- [存量规则无 schedule 字段] → 判定函数视无 schedule 为全天候，行为与升级前一致（已列兼容场景）。

## Migration Plan

1. 后端先发（新字段可选、旧载荷兼容）→ 前端后发；期间控制中心旧表单仍可保存（type 缺省 normal）。
2. 上线后管理员在控制中心把现有「值班号规则」改存为值班类型（阈值/时段/值班对象重填一次）。
3. 回滚：镜像回退即可，规则 JSON 中新增字段旧代码忽略（`resolve_tiers` 只读白名单字段），无存储迁移。

## Open Questions

（无——阈值默认值、时段样例均由控制中心配置，无内置预设；`notify_wx_ids` 上限沿用在职账号校验，无独立上限需求。）
