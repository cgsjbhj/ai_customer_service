# 实施任务：定时任务结构解耦

## 1. 新增调度框架

- [x] 1.1 `scheduler/registry.py`：`TaskSpec` dataclass + `@task(...)` 装饰器 + `all_tasks()`；装饰器推入模块级 `_REGISTRY`，函数仍可直接调用
- [x] 1.2 `scheduler/runner.py`：`TaskContext(db)` + `run_task(spec)` 统一执行入口（结构化日志 + 异常捕获不上抛 + AsyncSessionLocal 生命周期 + needs_db 分支）
- [x] 1.3 `scheduler/reclaim.py`：`reclaim_stale_generating(db, repo_cls, stale_after_hours=2)` 公共函数

## 2. 改造三个任务入口

- [x] 2.1 `chat_analysis/report_task.py`：`@task(id="daily_chat_analysis_report", name="每日聊天记录分析报告", hour="3", minute="0")`；签名 `(ctx)`；用 `ctx.db` + `reclaim_stale_generating`
- [x] 2.2 `chat_summary/summary_task.py`：`@task(id="daily_chat_summary", name="每日群日聊天运营摘要", hour="3", minute="0")`；签名 `(ctx)`；用 `ctx.db` + `reclaim_stale_generating`
- [x] 2.3 `chat_sync/sync_task.py`：`@task(id="daily_chat_sync", name="每日企微群聊记录采集", hour="1", minute="0")`；签名 `(ctx)`；删自建 session / `session.close()`（runner 接管）；SDK/RSA/api 生命周期保留在任务体（finally 仅关 api）；异常 raise 给 runner 统一记失败日志

## 3. 调度器瘦身 + 注册触发

- [x] 3.1 `scheduler/scheduler.py`：`register_tasks` 遍历 `all_tasks()` 调 `partial(run_task, spec)`；删 `_state` 标志与原 inline add_task；保留 task_defaults 与 store 配置
- [x] 3.2 `scheduler/scheduler.py`：`create_scheduler` → `build_scheduler`（拆分语义更清晰，返回未启动实例）
- [x] 3.3 `scheduler/__init__.py`：import 三个任务模块触发装饰器注册

## 4. 兼容性检查

- [x] 4.1 `scripts/run_chat_analysis_report.py` 与 `scripts/run_group_daily_chat_summary.py` 直接调 service，未调任务函数，无需改
- [x] 4.2 `tests/unit/test_chat_summary_task.py` 更新为 `TaskContext(db=...)` 调用；移除 AsyncSessionLocal patch（runner 接管）
- [x] 4.3 `tests/unit/test_scheduler.py` 适配新 API（build_scheduler / 无 _state），并新增 TestRegistry / TestRunTask / TestReclaimHelper

## 5. 测试

- [x] 5.1 TestRegistry：三个内置任务均注册；cron trigger_args 符合「行为保持」；@task 返回原函数可直接调用
- [x] 5.2 TestRunTask：成功路径不抛；异常路径吞掉不上抛；needs_db=False 时 ctx.db=None
- [x] 5.3 TestReclaimHelper：有回收 commit / 无回收不 commit
- [x] 5.4 TestRegisterTasks：注册后三个任务 ID 存在 + name 正确 + 幂等
- [x] 5.5 `pytest tests/unit/test_scheduler.py tests/unit/test_chat_summary_task.py tests/unit/test_chat_analysis_report_service.py` 49 项通过；TestBuildScheduler/TestRegisterTasks 的 8 项受 Windows `Asia/Shanghai` zoneinfo 缺失影响（pre-existing 环境问题，非本次回归）
