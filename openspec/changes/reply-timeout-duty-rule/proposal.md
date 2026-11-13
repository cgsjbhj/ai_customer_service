# Proposal

## Why

超时提醒已在生产开启（2026-11-10 起阈值 600s），但**值班号（GuanMaiKeFu1~5）在任何群的绑定并集之外**，而现行规则引擎只对绑定并集内负责人逐人解析档位——用户配置的「值班号规则」结构性空转，值班号永远收不到提醒。同时下班时段与周末正是绑定负责人离线、最需要值班号响应的窗口，现行规则虽有生效时段字段，但实现存在**跨零点区间恒假**（如 18:30→次日09:00 永不命中）与**UTC 时区错位**（按 UTC 时刻比对北京时间语义）两个缺陷，且控制中心没有时段编辑入口，时段规则实际不可用。

## What Changes

- 规则新增「值班规则」类型（`type=duty`）：提醒对象为规则指定的在职账号集合（`notify_wx_ids`，通常为值班号），**不受群绑定并集约束**；按群名关键词（留空=全部绑定群）命中范围，按规则自身阈值判定
- 值班规则仅在**生效时段内**触发提醒；时段与阈值全部由控制中心自定义配置，无内置预设
- 生效时段语义修正：星期多选（工作日/周末/自定义星期几）、起止时间区间**支持跨零点**（start > end 时视为次日，如 18:30–09:00）、一律按北京时间（Asia/Shanghai）判定；普通规则的时段判定同步修复
- 值班对象按（回合 × 人）至多提醒一次，复用既有 `ru:` 标记语义；值班提醒落超时事件（`rule_name`=值班规则名），供记录页与指标使用
- 控制中心规则编辑器扩展：规则类型切换（普通/值班）、生效时段编辑（星期多选 + 起止时间）、值班对象多选（在职账号选择器）；阈值分钟录入等既有交互不变

## Capabilities

### New Capabilities

（无——本变更全部为既有能力的 requirement 扩展）

### Modified Capabilities

- `reply-timeout-reminder`: 「提醒路由」requirement 扩展——值班规则产生**绑定外提醒对象**的路由；「超时判定与同回合一次提醒」requirement 扩展——值班规则按（回合 × 值班对象）至多一次，且参与回合"全员提醒完"判定
- `system-config`: 「超时配置项」requirement 扩展——规则 schema 增加类型字段（普通/值班）与值班对象集合；生效时段 schema 明确星期多选与跨零点语义；保存校验覆盖新字段
- `console-rules-config`: 新增 requirement——规则编辑器支持规则类型、生效时段（星期多选 + 跨零点时间区间）与值班对象的编辑

## Impact

- **后端**：`app/services/reply_timeout_rules.py`（`_in_schedule` 跨零点+时区修复、值班规则解析）、`app/services/reply_timeout_remind.py`（`route_and_push_v2` 值班路由与 all_done）、`app/services/system_config_service.py`（规则校验扩展）、`app/schemas/system_config.py`（规则 schema 字段）
- **前端**：`frontend/src/views/console/ConsoleView.vue`（规则编辑器）、`frontend/src/api/modules/reply-timeout.ts`（类型）
- **存储**：无 DDL——规则存于 `system_configs.reply_timeout.rules` JSON；事件复用 `reply_timeout_events` 表
- **API**：`save_timeout_rules` / `get_timeout_rules` 载荷新增可选字段，向后兼容（旧规则视为普通规则），无破坏性变更
- **测试**：`reply_timeout_rules`（时段/时区/值班解析纯函数）、`reply_timeout_remind`（值班路由/once/all_done）、`system_config_service`（校验）、ConsoleView vitest
