# scheduler-task-framework Specification

## Purpose
TBD - created by archiving change decouple-scheduler-task-framework. Update Purpose after archive.

## Requirements

### Requirement: 任务自描述注册表

系统 SHALL 提供 `@task(id, name, **trigger_args)` 装饰器：被装饰的异步函数自动连同元数据推入模块级注册表，函数本身仍可直接 import 与调用。`all_tasks()` SHALL 返回注册表中全部 `TaskSpec`。`TaskSpec` 字段至少包含 `func`、`id`、`name`、`trigger`（默认 `"cron"`）、`trigger_args`（如 `hour/minute`）、`needs_db`（默认 True）。

#### Scenario: 装饰并注册

- **WHEN** 模块定义 `@task(id="x", name="X", hour="3", minute="0") async def x(ctx): ...` 并被 import
- **THEN** `all_tasks()` 含一条 id="x" 的 TaskSpec；函数 `x` 仍可被直接调用

#### Scenario: 未装饰函数不进注册表

- **WHEN** 一个普通 async 函数未加 `@task`
- **THEN** `all_tasks()` 不包含它

### Requirement: 公共运行时

系统 SHALL 提供 `run_task(spec)` 协程作为统一执行入口：
- 任务开始/完成/失败都输出结构化日志，含 `id`、`name`、`elapsed_seconds`；失败用 `logger.exception` 记完整 traceback
- `needs_db=True` 时由 runner 用 `AsyncSessionLocal()` 上下文管理 session，构造 `TaskContext(db=...)` 传给任务函数；`needs_db=False` 时 `db=None`
- 任务函数抛出的异常 SHALL 被 runner 捕获并记录，不得上抛到调度器（避免 asyncz 不可观测的失败）

#### Scenario: 任务正常完成

- **WHEN** 一个 `@task` 函数执行成功
- **THEN** 日志输出「定时任务开始」与「定时任务完成: id=X elapsed=Ys」；DB session 正常关闭

#### Scenario: 任务抛异常

- **WHEN** 任务函数抛 RuntimeError
- **THEN** runner 记录「定时任务失败: id=X」+ 完整 traceback；DB session 通过 `async with` 自动回滚/关闭；异常不上抛

### Requirement: 回收僵死任务公共函数

系统 SHALL 提供 `reclaim_stale_generating(db, repo_cls, stale_after_hours=2)`：实例化 `repo_cls(db)` → 调其 `reclaim_stale_generating(utcnow - stale_after_hours)` → 有回收则 `db.commit()` → 返回回收条数。report_task 与 summary_task MUST 复用此函数，禁止各自 inline。

#### Scenario: 有僵死记录

- **WHEN** repo 返回回收 3 条
- **THEN** 函数 commit 并返回 3

#### Scenario: 无僵死记录

- **WHEN** repo 返回 0
- **THEN** 不 commit，返回 0

### Requirement: 调度器注册遍历注册表

`scheduler.py::register_tasks(scheduler)` SHALL 遍历 `all_tasks()` 调用 `scheduler.add_task(partial(run_task, spec), trigger=spec.trigger, id=spec.id, name=spec.name, replace_existing=True, **spec.trigger_args)`，MUST NOT 出现任何具体任务名/触发时间的硬编码。MUST 移除原 `_state["registered"]` 全局标志（`replace_existing=True` 已保证幂等）。

#### Scenario: 添加新任务不改 scheduler.py

- **WHEN** 新增一个 `@task` 装饰的任务模块并在 `scheduler/__init__.py` import
- **THEN** 重启调度器后该任务自动注册，`scheduler.py` 文件无修改

### Requirement: 行为保持

重构后以下行为 MUST 保持不变：
- 三个任务 ID（`daily_chat_sync` / `daily_chat_summary` / `daily_chat_analysis_report`）
- cron 时间：sync=01:00、summary=03:00、analysis=03:00（Asia/Shanghai）
- task_defaults：`coalesce=True`、`max_instances=1`、`mistrigger_grace_time=300`
- timezone=`Asia/Shanghai`
- RedisStore 持久化配置

#### Scenario: cron 时间不变

- **WHEN** 重启调度器读取注册表
- **THEN** daily_chat_sync 触发为 hour=1 minute=0；daily_chat_summary 与 daily_chat_analysis_report 均为 hour=3 minute=0
