# Tasks

## 1. 规则引擎：报告侧阈值解析纯函数

- [x] 1.1 `app/services/reply_timeout_rules.py` 新增 `resolve_report_threshold_seconds(room_name, bound_staff, rules, at, default_threshold, judge_wx_id)` 纯函数（内部复用 `resolve_tiers`；judge 命中取该人档，None/未命中取最小档，未绑定群回落默认），Sphinx docstring 齐全；验证：新增/扩展 `tests/unit/` 规则引擎单测覆盖全分支（分档命中、未回复取最小档、未绑定回落、生效时段按 at 锚定含跨零点、值班规则排除、非法阈值回落 900）
- [x] 1.2 `cd backend && .venv/Scripts/python.exe -m pytest tests/unit/ -k timeout -v` 全部通过

## 2. 报告判定接入控制中心

- [x] 2.1 `app/services/chat_analysis_report.py` 事件构建：每轮生成时现读 `SystemConfigService.get_reply_timeout_config()`（忽略 `enabled`）+ `get_timeout_rules()`，逐事件以问题时间（北京时间）调 `resolve_report_threshold_seconds` 解析生效阈值并经 `TimeoutSpecification` 判定 `is_timeout`；删除 `settings.CHAT_ANALYSIS_TIMEOUT_SECONDS` 引用；日志记录当轮生效全局阈值与规则数；验证：service 级测试见 2.3
- [x] 2.2 `app/core/config.py` 中 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 注释改为「仅离线脚本使用，线上判定走控制中心」；验证：`grep -rn "CHAT_ANALYSIS_TIMEOUT_SECONDS backend/app"` 仅剩 config 定义
- [x] 2.3 更新/新增报告 service 测试：原 monkeypatch `settings.CHAT_ANALYSIS_TIMEOUT_SECONDS` 的用例改为 seed `system_config` 表，新增「控制中心阈值→事件 is_timeout 跟随」「分档规则按回复人生效」「enabled=False 日报照常统计」「改配置后已生成报告数字不变（快照）」；验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_report_service.py tests/integration/test_chat_analysis_report_api.py -v` 通过
- [x] 2.4 离线脚本口径确认：`scripts/migrate_binding_groups.py`、`scripts/dryrun_any_staff_replay.py` 保持 env 阈值并补注释说明；验证：脚本 dry-run 不报错

## 3. 回归与集成验证

- [x] 3.1 后端全量：`cd backend && .venv/Scripts/python.exe -m pytest --cov=app --cov-fail-under=70` 通过（读路径测试零改动通过 = 快照口径未破坏）
- [x] 3.2 消费方核查：`grep -rn "is_timeout\|CHAT_ANALYSIS_TIMEOUT" backend/app` 确认读路径（repo/月报/导出/分享）无第二判定入口、无遗漏 env 引用

## 4. 控制中心说明文案（可选，不阻塞合入）

- [x] 4.1 前端控制中心超时配置处补充说明「该阈值与规则同时作用于超时提醒与日报超时统计」（仅文案，走 frontend 流程）；验证：`cd frontend && npx vitest run` 通过

## Workflow follow-up

- 上线前核对生产 `.env.{APP_ENV}` 的 `CHAT_ANALYSIS_TIMEOUT_SECONDS`：非 900 或已覆写时，先在控制中心写入同值再发布（见 design.md Migration Plan）
- 实施走 `/opsx:apply`，完成后 `/opsx:archive`；归档时同步设计文档到 `gm-kb/design/unify-report-timeout-rules/` 供知识库检索
