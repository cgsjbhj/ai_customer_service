## Context

现有 scheduler 架构：`@task` 装饰器把任务连同元数据（id / cron `trigger_args` / `needs_db`）推入进程内注册表 `scheduler.registry._REGISTRY`，`all_tasks()` 返回其快照；`run_task(spec)` 是统一执行入口，管 `AsyncSessionLocal` 生命周期 + 结构化日志 + **吞异常**（catch 所有异常只记日志、不上抛，避免 asyncz 调度循环因单任务失败而崩溃）。`run_task` 现有 5 个调用方全部在 `register_tasks` 的 `add_task(..., args=(spec,))` 里——即 asyncz 调度触发时调用，**均不传第二个参数**。

任务模块通过 `load_task_modules()` 显式 `importlib.import_module` 触发 `@task` 注册；不调用它则 `all_tasks()` 为空。当前 3 个已启用 cron 任务：`daily_chat_sync`(01:00 数据源) / `daily_chat_analysis_report`(03:00) / `daily_chat_summary`(03:00)；`cleanup_pending_file_records` 用 interval 触发器但当前被注释、未启用。

动机见 `proposal.md - Why`。行为契约见 `specs/task-rerun/spec.md`。

## Goals / Non-Goals

**Goals:**

- 通用重跑任意已注册定时任务，复用 `run_task`，零重复执行逻辑。
- 多任务按 cron 触发先后排序后串行 fail-fast，保护「数据源→下游」依赖。
- 进程退出码 0/1/2 反馈结果，可被脚本/CI 消费。

**Non-Goals:**

- 不改调度器注册、触发器配置或 RedisStore 持久化逻辑。
- 不向任务体透传额外参数——重跑即「按原样再执行一次」，依赖各任务自身的幂等性（见 Risks）。
- 不做后端 API / 前端入口（红线：后端前端隔离，且运维工具 CLI 最直接）。
- 不做指定日期范围的补拉（`daily_chat_sync` 专用场景，属未来独立 capability）。
- 不做跨进程分布式互斥锁（当前为人工偶发操作，见 Risks）。

## Decisions

### D1：薄 CLI 包装 `run_task`，新增 `reraise: bool = False` 参数

重跑器直接 `asyncio.run(run_task(spec, reraise=True))`，不复制 session/日志/异常逻辑。`run_task` 加 `reraise` 参数：默认 `False` 时行为与现状逐字节一致（吞异常，asyncz 调度场景）；`True` 时在记完日志后 `raise`，让异常上抛、由重跑器捕获后设退出码。

**为何不选替代方案：**

- *独立执行路径（脚本自己管 session + 调 `spec.func`）*：与 `run_task` 逻辑重复，长期维护两套执行行为，违背「零重复」目标。
- *`run_task` 返回成功/失败状态码*：语义弱（丢失真实异常对象与调用栈），重跑器无法输出可定位的 traceback。
- *新增 `run_task_or_raise` 并复制 `run_task` 主体*：函数体重复，改一处要改两处。

加默认值参数 **不属于**「兼容性代码」——它是新功能参数（控制异常传播策略），不是版本适配或向后兼容垫片；现有调用方不传它即维持原行为。

### D2：排序键 `(int(hour), int(minute), registry_index)`

`trigger_args` 中的 `hour`/`minute` 是字符串（如 `"1"`、`"0"`），排序前转 int；以 `(hour, minute)` 为主序保证 cron 早的任务先跑（保护 `daily_chat_sync` 01:00 先于两个 03:00 下游）。同 cron 时刻的任务（`report` 与 `summary` 均 03:00）以 `registry_index`（`_REGISTRY` 的 append 顺序，即 `_TASK_MODULES` 声明顺序）做稳定 tie-break，保证多次重跑顺序恒定。

**边界——interval 触发器：** `cleanup_pending_file_records` 用 `trigger="interval"` 无 `hour`/`minute`，排序时取不到这两个键。决策：缺 `hour`/`minute` 的任务排在所有 cron 任务之后、彼此按注册序。该任务当前未启用（不在 `all_tasks()`），但代码须对未启用或未来启用的 interval 任务健壮，不因缺键崩溃。

**为何不选替代方案：**

- *硬编码数据依赖顺序（sync→report→summary）*：不通用，新增任务要改重跑器。
- *id 字典序 tie-break*：违背「cron 先后」语义，且 id 命名变更会改变顺序。

### D3：fail-fast（任一失败立即停止）

`daily_chat_sync` 是数据源，它失败后下游 `report`/`summary` 没有新数据可处理，继续跑是无谓消耗。决策：串行循环中 `run_task(spec, reraise=True)` 抛异常即 `break`，输出 traceback，退出码 1。

**为何不选替代方案：**

- *继续跑完 + 汇总成败*：违背数据依赖保护，且补偿场景需要「尽早暴露根因」。
- *默认 fail-fast + `--continue-on-error` 开关*：YAGNI，当前无此诉求，未来按需加。

### D4：退出码约定 0 / 1 / 2

`0` 全部成功；`1` 任务执行失败（fail-fast 触发）；`2` 任务 id 不存在或参数缺失/冲突（含未知 id 时输出可用任务清单）。遵循 POSIX 惯例（0 成功、非零失败），`2` 与 `1` 区分「配置错误」与「执行错误」便于运维快速判断是「id 写错」还是「任务真崩了」。

### D5：入口必须先 `load_task_modules()`

重跑器启动第一步 `load_task_modules()`，否则 `all_tasks()` 返回空列表、`--list` 与重跑均无任务可选。与 `run_scheduler()` 的启动顺序一致。

## Risks / Trade-offs

- **[run_task 加参数影响现有调度]** → `reraise` 默认 `False`，现有 asyncz 调用链 `args=(spec,)` 不传它，行为不变；单测显式覆盖 `reraise=False`（吞异常）与 `reraise=True`（抛出）两条路径。

- **[重跑与调度进程并发执行同一任务]** → 调度器的 `max_instances=1` 互斥仅在 asyncz 调度进程内生效，**管不到独立的重跑器进程**。若运维在 01:00 调度触发 `daily_chat_sync` 的同时手动重跑同一任务，两进程会并发执行同一任务体。缓解：重跑是人工偶发操作，运维应避开调度时刻；`daily_chat_sync` 的 `last_seq` 增量推进在 DB 事务内，最坏情况是重复拉取少量消息（upsert 幂等）。未来若频次升高再评估跨进程分布式锁（Non-Goal）。

- **[重跑幂等性依赖各任务自身设计]** → `daily_chat_sync` 基于 `last_seq` 增量，重跑只拉 seq 之后的新消息，安全；但若 `last_seq` 已推进而中间存在历史缺口，单次重跑不补历史（依赖 `get_missing_dates` 自动判断缺失日）。`report`/`summary` 覆盖写，重跑不产生重复。此为各任务的既有语义，重跑器不额外保证。

- **[排序依赖 trigger_args 字符串解析]** → `hour`/`minute` 转 int 时须容错；缺失键走 D2 的 interval 降级分支。单测覆盖正常 cron、同 cron tie-break、缺键降级三类。

## Migration Plan

- **部署**：无 DB 迁移、无 API 变更。`run_task` 改动向后兼容（默认参数）；`scripts/rerun_task.py` 随代码发布即可用。
- **回滚**：删除 `scripts/rerun_task.py` 与 `tests/unit/test_rerun_task.py`，`revert` `scheduler/runner.py` 的 `reraise` 一行。无遗留状态。

## Open Questions

- 未来是否需要 `--dry-run` 预览排序结果而不实际执行？当前可 defer——`--list` 已能查看任务清单，排序逻辑在单测中可见，无紧急诉求。
