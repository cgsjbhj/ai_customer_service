# Design

## Context

超时判定的唯一写入口在 `app/services/chat_analysis_report.py` 事件构建（当前 :1251 处 `TimeoutSpecification(settings.CHAT_ANALYSIS_TIMEOUT_SECONDS)`，:1306 逐事件落 `is_timeout`）；所有读路径（repo 聚合 :275/:515、月报、导出、分享）只消费落库的 `is_timeout` 布尔快照。提醒侧规则引擎 `app/services/reply_timeout_rules.py` 已提供纯函数 `resolve_tiers(room_name, bound_staff, rules, now, default_threshold)`（逐人解析适用规则最小阈值，含范围命中/生效时段/值班排除）。控制中心配置经 `SystemConfigService` 每轮现读、免缓存。

选定的产品口径（用户已拍板 2026-11-24）：**日报超时独立配置**——与提醒同机制（控制中心动态配置 + 全局阈值 + 分人分档规则同构），但**完全独立的两套配置、互不影响**。提醒的 10 分钟只是催办，不代表 10 分钟即超时；日报超时有自己的独立口径。**落库快照**（历史不重算）。

## Goals / Non-Goals

**Goals:**

- 事件落库时 `is_timeout` 按日报超时独立配置当时生效的规则解析判定
- 提醒配置（`reply_timeout.*` 键、开关、规则、白名单）零改动、零风险
- 读路径（清单/KPI/月报/导出/分享）零改动，API 契约不变
- 解析逻辑复用既有规则引擎，不复制第二套范围/时段判定

**Non-Goals:**

- 不做提醒与日报配置的联动/同步（两套配置各自独立演进）
- 不做历史事件重算/一键重刷工具
- 日报超时规则不含值班类型（type=duty 是提醒推送概念，统计无意义）、不含通知对象、不含白名单（收尾过滤继续走意图分类 `CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS`）
- 不改提醒侧 UI 交互（仅澄清文案）

## Decisions

### D1: 日报超时独立配置键 + 复用规则引擎

新增配置键（`system_config` 表，与提醒键完全独立）：

- `report_timeout.threshold_seconds` — 全局默认阈值（值域 60–3600，缺省/非法回落 900）
- `report_timeout.rules` — 分人分档规则集（结构与提醒规则同构，无 duty/notify）

`SystemConfigService` 新增 `get_report_timeout_config()`（返回阈值+规则，报告构建每轮现读）与保存方法（复用从 `save_timeout_rules` 提取的规则结构校验 `_validate_rule_shape` / 范围归一 `_normalize_rule_scope`，allow_duty=False、notify 字段丢弃）。

判定写入口：`chat_analysis_report.py` 事件构建处改为读 `get_report_timeout_config()`，逐事件调新增纯函数 `resolve_report_threshold_seconds`（规则引擎的家，语义与提醒侧共用）后仍经 `TimeoutSpecification` 判定（保持「全系统唯一超时判定」断言）：

```
resolve_report_threshold_seconds(room_name, bound_staff, rules, at, default_threshold, judge_wx_id) -> int
```

- `bound_staff` 为空（未绑定群）→ `default_threshold`
- `tiers = resolve_tiers(room_name, bound_staff, rules, at, default_threshold)`
- `judge_wx_id` 命中 tiers（已回复事件，绑定群替回已在上游剔除，回复人必 ∈ 绑定集）→ 该人档位
- `judge_wx_id` 为 None（未回复事件）或未命中（异常数据兜底）→ tiers 最小档

备选：日报读提醒同一份配置 — **被用户否决**（提醒的催办阈值 ≠ 超时判定口径，划等号会让两边的数字互相污染）。备选：在 report service 里私有实现一套解析 — 否决，会复制范围命中/时段判定逻辑。

### D2: 生效时段锚点 = 客户问题消息时间（北京时间）

`at` 取 `pe.question_msgtime` 转 datetime。与提醒侧「回合开启即按当时规则等待」语义对齐（等待从问题发出开始计时），且天然处理报告时段（day/evening/night）与规则时段的交叉。备选：回复时间锚点 — 否决，等待跨时段时归属摇摆。

### D3: 未回复事件按绑定集合最小档

共享群多绑定人时取最小档（「谁最该回」的最紧口径）；独占单人群最小档即该人档，与 `assigned_staff_id` 归责等价，无需按 staff_id 反查 wx。与提醒侧 `min_threshold_ms` 的取窗语义同构。

### D4: 配置读取时机与失败语义

每次报告任务运行现读配置（与 scan_task 相同模式，改完即生效于下一时段报告）。读库失败异常上抛（fail-loud，不静默回退 env）——报告任务失败可重跑，静默回退会造成无感知的口径漂移。

### D5: API 与前端

- 端点：`/system-configs/report-timeout/get`（阈值+规则一并返回）、`/system-configs/report-timeout/save`（阈值）、`/system-configs/report-timeout/rules/save`（规则整体替换）；全部 POST、认证保护、保存记变更人
- 前端：控制中心新增「日报超时统计」卡片（阈值分钟录入 + 分档规则抽屉，抽屉为独立组件不触碰提醒抽屉）；提醒卡片文案澄清「提醒阈值仅控制催办推送，不影响日报超时口径」
- 日报超时规则抽屉复用提醒规则编辑的交互形态（负责人多选/阈值分钟/关键词标签多选/负责人范围/星期+起止时段），无类型切换、无值班对象、无白名单

### D6: `CHAT_ANALYSIS_TIMEOUT_SECONDS` 退役路径

report 判定路径删引用；`scripts/migrate_binding_groups.py`、`scripts/dryrun_any_staff_replay.py` 两个离线脚本保留 env 口径（无控制中心会话上下文，离线对账用途）；`config.py` 注释改为「仅离线脚本使用，线上判定走控制中心日报超时配置」。

### D7: 测试策略

- 单元：`resolve_report_threshold_seconds` 全分支（分档命中/最小档/未绑定回落/时段锚定含跨零点/值班规则排除/非法阈值回落）
- service 级：报告事件构建打桩 `SystemConfigService.get_report_timeout_config`，覆盖「日报超时配置→事件 is_timeout 跟随」「分档规则按回复人生效」「提醒配置不影响日报判定」「改配置后已生成报告数字不变（快照）」
- 配置层：`get_report_timeout_config` 回落（未配置 900/空规则）、阈值与规则保存校验（越界/非在职/duty 拒绝）、与提醒键的独立性（写提醒键不影响日报读数）
- API：新端点正反向集成测试
- 回归：读路径测试零改动即通过（验证快照口径未破坏）；提醒侧全部测试零改动通过（验证零改动承诺）

## Risks / Trade-offs

- [两套规则配置增加运营理解成本] → 提醒卡片与日报卡片文案各自声明作用域；值域与编辑交互同构降低学习成本
- [日内口径混合：同日先 900 后改 300，前段时段按 900 判定] → spec 已声明快照语义为预期行为；报告生成日志记录当轮生效阈值便于对账
- [每事件调用一次解析（人×规则纯计算）] → 每日事件量数千级，开销可忽略；不预做缓存，量化后再说
- [上线前 env 覆写未迁移导致口径漂移] → Migration 步骤强制核对

## Migration Plan

1. 上线前核对生产 `.env.{APP_ENV}` 的 `CHAT_ANALYSIS_TIMEOUT_SECONDS`：若非 900/未配置，先在控制中心「日报超时统计」写入同值再发布
2. 发布后自动生效于下一时段报告生成；控制中心后续改值即生效，无需重启
3. 回滚：revert 代码即回 env 口径（env 未覆写时无数字漂移）；已按新口径落库的事件保持快照不回刷

## Open Questions

（无 — 配置形态与规则复杂度已于 2026-11-24 与用户确认：完全独立两套配置 + 与提醒规则同构）
