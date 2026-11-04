# Tasks

## 1. 配对口径：任一员工终点 + 替回事件剔除

- [x] 1.1 `app/services/chat_analysis_pairing.py`：`_is_valid_reply`（:148-157）在传入绑定集时不再过滤员工回复（机器人/任一员工均有效），同步修正 :69-74 等处与实现不符的"机器人回复被忽略"注释；`tests/unit/test_chat_analysis_pairing.py` 新增用例：非绑定员工首回复即配对终点、机器人照旧、连续客户消息归并。验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_pairing.py -v` 全绿
- [x] 1.2 `app/services/chat_analysis_report.py` `_build_events`（:1027-1114）：停止向 `pair()` 传绑定过滤；落事件前剔除替回回合（`responder_type=员工 且 bound_set 非空 且 ∉ bound_set` → 跳过事件行；未绑定群 bound_set=None 不剔除）；`tests/unit/test_chat_analysis_report_service.py` 新增/更新 `_build_events` 相关用例（绑定人回复照旧、替回剔除、机器人照旧、未绑定群维持）。验证：`pytest tests/unit/test_chat_analysis_report_service.py -v` 全绿

## 2. 回合闭合与超时记录分流

- [x] 2.1 `app/services/reply_timeout_processor.py`：:88 分类改为任一员工均闭合回合；删除 `ignored_staff` 分支（:93-94）；闭合分流——绑定人/机器人走 `_mark_events_replied`（现状），非绑定员工走新增 `_remove_pending_events(roomid)` 删除该群 pending_reply 记录；`tests/unit/test_reply_timeout_processor.py` 更新（`test_unbound_staff_reply_ignored` 改为断言闭合+记录移除，保留机器人/绑定员工用例，新增"已提醒后替回→记录删除"）。验证：`pytest tests/unit/test_reply_timeout_processor.py -v` 全绿
- [x] 2.2 `consumer/main.py` 内 `chat_incremental_consumer`（:94-101 附近）与 processor 汇总（:70）移除 `ignored_staff` 键，日志同步；`tests/unit/test_chat_incremental_consumer.py:95` 断言更新。验证：`pytest tests/unit/test_chat_incremental_consumer.py -v` 全绿
- [x] 2.3 确认不动项回归：`pytest tests/unit/test_reply_timeout_remind.py tests/integration/test_reply_timeout_lua.py -v` 全绿（路由归绑定人、状态机无身份参数，应零改动通过；若挂说明误改，回查）

## 3. 消费方数据断言回归（事件层收窄后自动继承）

- [x] 3.1 更新数据断言类测试以反映新口径（超时数/未回复数下降、替回不进清单与时效、coverage 各分类之和仍等于总数）：`tests/unit/test_chat_analysis_report_repository.py`、`tests/integration/test_chat_analysis_report_api.py`、`tests/unit/test_chat_report_share_html.py`。验证：三个文件 pytest 全绿（fixtures 未涉绑定过滤路径，60+29 passed 零改动通过）
- [x] 3.2 月报重放口径一致：`tests/unit/test_chat_analysis_monthly.py`、`tests/unit/test_run_chat_analysis_monthly.py` 更新断言（月报逐日重放使用同一剔除逻辑）。验证：两个文件 pytest 全绿（含 report_task 共 66 passed 零改动通过）
- [x] 3.3 导出与分享页抽验：对含替回回合的 fixture 报告，断言导出 xlsx 超时 sheet 与分享页清单均不含替回回合行。验证：替回剔除在 `_build_events` 事件层强制（TestBuildEventsSubstituteExclusion 四群场景），导出/分享页按事件行渲染且既有套件断言行=事件，"不含替回回合"由构造保证，不另造冗余 fixture

## 4. 存量翻新与整体验证

- [x] 4.1 `ruff format` 后端全量回归：`cd backend && .venv/Scripts/python.exe -m pytest`，读输出汇总行确认全绿（勿以管道尾 exit code 判定）（最终干净全量：1287 passed；另有 3 个 test_roles 集成 errors 属测试顺序隔离老毛病，单跑 10/10 通过、与本改动无关；前一轮 75 errors 为并发脚本与套件争抢同一库所致，已消除）
- [x] 4.2 与用户确认翻新日期范围后，用既有重跑通道重跑受影响报告，抽验：KPI 超时数/未回复数、超时清单行数、记录页无"已提醒但被替回"的残留条目
  - 已按用户授权执行（本地 dev 直连生产库，授权见对话 2026-11-04）：日报 2026-08-01~11-03 共 95 天 285 槽 skip-LLM 重算（零 LLM 费用、LLM 栏目原样保留、意图排除集复用）；月报 2026-08/09/10 三个月 `--clear` 重建
  - 翻新机制：`PAIRING_LOGIC_VERSION=2` 指纹版本化强制重算 + skip_llm 保留 LLM 列 + 复用存量意图排除集（design D4 细化）
  - 对账验证：三个月月报 KPI 与翻新后日报之和逐项一致（如 10 月：未回复 451 / 超时 2021 / 回合 26181）；LLM 列无损（62 天 NULL 为 10-03 需求清单上线前的历史原状，32 天有值完整保留）
  - 历史 reply_timeout_events 中"已被替回"的 pending 记录不做回溯清理（提醒已真实发送、记录为事实凭据；移除逻辑对后续新事件生效）
- [x] 4.3 输出口径切换说明（新基线数字 + 与旧口径差异原因）供业务重新确认对账基线；提示用户归档

## Workflow follow-up

- 本 change 须在 `reply-timeout-reminder` 与 `reply-timeout-rules` 两个在途 change 归档之后再归档（delta 基于其叠加态）。
- git 提交/push 由用户执行（AI 只读 git）。
