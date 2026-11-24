# Tasks

> 口径修正（2026-11-24 用户确认）：日报超时与提醒为**完全独立两套配置**（提醒的 10 分钟只是催办，≠ 10 分钟即超时）；
> 原「与提醒同一份配置」实现已按独立配置口径重做。

## 1. 规则引擎：报告侧阈值解析纯函数（配置无关，沿用）

- [x] 1.1 `app/services/reply_timeout_rules.py` 新增 `resolve_report_threshold_seconds(room_name, bound_staff, rules, at, default_threshold, judge_wx_id)` 纯函数（内部复用 `resolve_tiers`；judge 命中取该人档，None/未命中取最小档，未绑定群回落默认），Sphinx docstring 齐全；验证：新增/扩展 `tests/unit/` 规则引擎单测覆盖全分支（分档命中、未回复取最小档、未绑定回落、生效时段按 at 锚定含跨零点、值班规则排除、非法阈值回落 900）
- [x] 1.2 `cd backend && .venv/Scripts/python.exe -m pytest tests/unit/ -k timeout -v` 全部通过

## 2. 日报超时独立配置（service + 端点）

- [x] 2.1 `app/services/system_config_service.py`：新增配置键 `report_timeout.threshold_seconds` / `report_timeout.rules` 与 `ReportTimeoutConfig`；新增 `get_report_timeout_config()`（阈值+规则一并返回，缺省/非法回落 900/空规则）、`save_report_timeout_threshold()`（60–3600 校验）、`save_report_timeout_rules()`（整体替换；从 `save_timeout_rules` 提取共享的 `_validate_rule_shape`/`_normalize_rule_scope`，allow_duty=False、notify 字段丢弃、在职校验；提醒路径行为与错误消息保持不变）；验证：新增 service 单测覆盖回落/校验/与提醒键独立性
- [x] 2.2 `app/schemas/system_config.py` + `app/api/endpoints/system_configs.py`：新增 `/system-configs/report-timeout/get`（阈值+规则）、`/report-timeout/save`（阈值）、`/report-timeout/rules/save`（规则）；验证：新增集成测试（正向 + 越界/非法 400 + 与提醒配置互不污染）

## 3. 报告判定接入日报超时配置

- [x] 3.1 `app/services/chat_analysis_report.py` 事件构建：每轮生成时现读 `get_report_timeout_config()`，逐事件以问题时间（北京时间）调 `resolve_report_threshold_seconds` 解析生效阈值并经 `TimeoutSpecification` 判定 `is_timeout`；删除 `settings.CHAT_ANALYSIS_TIMEOUT_SECONDS` 引用；日志记录当轮生效全局阈值与规则数
- [x] 3.2 `app/core/config.py` 中 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 注释改为「仅离线脚本使用，线上判定走控制中心日报超时配置」；验证：`grep -rn "CHAT_ANALYSIS_TIMEOUT_SECONDS backend/app"` 仅剩 config 定义
- [x] 3.3 报告 service 测试：打桩 `get_report_timeout_config`，覆盖「日报超时阈值→事件 is_timeout 跟随」「分档规则按回复人生效」「提醒配置不影响日报判定（提醒阈值 300 时日报仍按 900）」「改配置后已生成报告数字不变（快照）」；验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_report_service.py tests/integration/test_chat_analysis_report_api.py -v` 通过
- [x] 3.4 离线脚本口径确认：`scripts/migrate_binding_groups.py`、`scripts/dryrun_any_staff_replay.py` 保持 env 阈值并补注释说明；验证：脚本编译通过

## 4. 前端：日报超时统计配置区

- [x] 4.1 撤回提醒卡片「同时作用于超时提醒与日报超时统计」的错误文案，改为「提醒阈值仅控制催办推送，不影响日报超时口径」
- [x] 4.2 `frontend/src/api/modules/system-config.ts` 新增日报超时配置 API（get/阈值 save/规则 save）与 `ReportTimeoutRule` 类型
- [x] 4.3 控制中心新增「日报超时统计」卡片（阈值分钟录入 + 保存）与分档规则抽屉（独立组件，同构交互：负责人多选/阈值分钟/群名关键词/负责人范围/星期+起止时段；无类型切换/值班/白名单）；验证：更新 `ConsoleView.spec.ts` mock 并补新卡片加载/保存测试，`cd frontend && npx vitest run` 通过

## 5. 回归与集成验证

- [ ] 5.1 后端全量：`cd backend && .venv/Scripts/python.exe -m pytest --cov=app --cov-fail-under=70` 通过（读路径与提醒侧测试零改动通过 = 快照口径与提醒零改动承诺未破坏）
- [x] 5.2 消费方核查：`grep -rn "is_timeout\|CHAT_ANALYSIS_TIMEOUT\|reply_timeout.threshold" backend/app` 确认报告判定只读 `report_timeout.*` 键、读路径无第二判定入口

## Workflow follow-up

- 上线前核对生产 `.env.{APP_ENV}` 的 `CHAT_ANALYSIS_TIMEOUT_SECONDS`：非 900 或已覆写时，先在控制中心「日报超时统计」写入同值再发布（见 design.md Migration Plan）
- 实施走 `/opsx:apply`，完成后 `/opsx:archive`；归档时同步设计文档到 `gm-kb/design/unify-report-timeout-rules/` 供知识库检索
