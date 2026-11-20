# Design

## Context

超时判定的唯一写入口在 `app/services/chat_analysis_report.py` 事件构建（当前 :1251 处 `TimeoutSpecification(settings.CHAT_ANALYSIS_TIMEOUT_SECONDS)`，:1306 逐事件落 `is_timeout`）；所有读路径（repo 聚合 :275/:515、月报、导出、分享）只消费落库的 `is_timeout` 布尔快照。提醒侧规则引擎 `app/services/reply_timeout_rules.py` 已提供纯函数 `resolve_tiers(room_name, bound_staff, rules, now, default_threshold)`（逐人解析适用规则最小阈值，含范围命中/生效时段/值班排除）。控制中心配置经 `SystemConfigService.get_reply_timeout_config()` / `get_timeout_rules()` 每轮现读、免缓存。

选定的产品口径（用户已拍板）：**复用提醒完整规则**（全局阈值 + 分人分档，同一份配置）；**落库快照**（历史不重算）。

## Goals / Non-Goals

**Goals:**

- 事件落库时 `is_timeout` 按控制中心当时生效的规则解析判定，与提醒完全同源
- 读路径（清单/KPI/月报/导出/分享）零改动，API 契约不变
- 解析逻辑复用既有规则引擎，不复制第二套范围/时段判定

**Non-Goals:**

- 不改结束语白名单口径（日报收尾过滤继续走意图分类 `CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS`，与提醒白名单的既有对齐关系不变）
- 不做历史事件重算/一键重刷工具
- 不改值班规则（type=duty）语义，日报不消费值班规则
- 控制中心 UI 交互不动，仅可选补充说明文案

## Decisions

### D1: 判定改造只落在唯一写入口，新增报告侧阈值解析纯函数

`chat_analysis_report.py` 事件构建处：每次报告生成现读一次配置（`get_reply_timeout_config()` 忽略 `enabled` + `get_timeout_rules()`），逐群逐事件解析生效阈值后仍经 `TimeoutSpecification` 判定（保持「全系统唯一超时判定」断言）。

在 `reply_timeout_rules.py` 新增纯函数（规则引擎的家，语义两边共用）：

```
resolve_report_threshold_seconds(room_name, bound_staff, rules, at, default_threshold, judge_wx_id) -> int
```

- `bound_staff` 为空（未绑定群）→ `default_threshold`
- `tiers = resolve_tiers(room_name, bound_staff, rules, at, default_threshold)`
- `judge_wx_id` 命中 tiers（已回复事件，绑定群替回已在上游剔除，回复人必 ∈ 绑定集）→ 该人档位
- `judge_wx_id` 为 None（未回复事件）或未命中（异常数据兜底）→ tiers 最小档

备选：在 report service 里私有实现一套解析 — 否决，会复制范围命中/时段判定逻辑，两套口径漂移风险正是本变更要消除的。

### D2: 生效时段锚点 = 客户问题消息时间（北京时间）

`at` 取 `pe.question_msgtime` 转 datetime。与提醒侧「回合开启即按当时规则等待」语义对齐（等待从问题发出开始计时），且天然处理报告时段（day/evening/night）与规则时段的交叉。备选：回复时间锚点 — 否决，等待跨时段时归属摇摆。

### D3: 未回复事件按绑定集合最小档

共享群多绑定人时取最小档（「谁最该回」的最紧口径）；独占单人群最小档即该人档，与 `assigned_staff_id` 归责等价，无需按 staff_id 反查 wx。与提醒侧 `min_threshold_ms` 的取窗语义同构。

### D4: 配置读取时机与失败语义

每次报告任务运行现读配置（与 scan_task 相同模式，改完即生效于下一时段报告）。读库失败异常上抛（fail-loud，不静默回退 env）——报告任务失败可重跑，静默回退会造成无感知的口径漂移。

### D5: `CHAT_ANALYSIS_TIMEOUT_SECONDS` 退役路径

report 判定路径删引用；`scripts/migrate_binding_groups.py`、`scripts/dryrun_any_staff_replay.py` 两个离线脚本保留 env 口径（无控制中心会话上下文，离线对账用途）；`config.py` 注释改为「仅离线脚本使用，线上判定走控制中心」。

### D6: 测试策略

- 单元：`resolve_report_threshold_seconds` 全分支（分档命中/最小档/未绑定回落/时段锚定/值班排除/非法阈值回落）
- service 级：现有 monkeypatch `settings.CHAT_ANALYSIS_TIMEOUT_SECONDS` 的报告测试改为 seed `system_config` 表（或 patch 解析入口），覆盖「配置改动→事件 is_timeout 跟随」「enabled=False 不影响统计」
- 回归：读路径测试零改动即通过（验证快照口径未破坏）

## Risks / Trade-offs

- [日内口径混合：同日先 900 后改 300，前段时段按 900 判定] → spec 已声明快照语义为预期行为；报告生成日志记录当轮生效阈值便于对账
- [resolve_tiers 以 wx userid 为键，与 report 的 `responder_wx_user_id` / 绑定集（wx ids）天然对齐，但离职员工wx仍可命中规则档] → 与提醒侧行为一致（读取不校验在职），保存时已校验；不额外处理
- [每事件调用一次解析（人×规则纯计算）] → 每日事件量数千级，开销可忽略；不预做缓存，量化后再说
- [上线前 env 覆写未迁移导致口径漂移] → Migration 步骤强制核对

## Migration Plan

1. 上线前核对生产 `.env.{APP_ENV}` 的 `CHAT_ANALYSIS_TIMEOUT_SECONDS`：若非 900/未配置，先在控制中心写入同值再发布
2. 发布后自动生效于下一时段报告生成；控制中心后续改值即生效，无需重启
3. 回滚：revert 代码即回 env 口径（env 未覆写时无数字漂移）；已按新口径落库的事件保持快照不回刷

## Open Questions

- 控制中心说明文案（"该阈值与规则同时作用于超时提醒与日报超时统计"）本次是否一并补充 — 任务列为可选项，不阻塞合入
