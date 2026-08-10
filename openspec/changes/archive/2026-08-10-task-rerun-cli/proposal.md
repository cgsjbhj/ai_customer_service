## Why

定时任务（`daily_chat_sync` / `daily_chat_summary` / `daily_chat_analysis_report`）偶发失败或被 misfire 丢弃时，缺少统一的手动补偿入口。现有 `scripts/run_group_daily_chat_summary.py` 仅覆盖单个 summary 任务、且绕过 `run_task` 直接调 service，无法复用 runner 的 DB session 生命周期与异常边界，也不能按调度先后串行重跑数据源→下游链路。运维需要一个通用、可按 cron 先后串行补偿、且能从 exit code 判断成败的工具。

## What Changes

- 新增 `scripts/rerun_task.py`：通用定时任务重跑 CLI，支持 `--list` / `--task <id> [<id>...]` / `--all`；选中的任务按 `(hour, minute, registry 注册序)` 排序后**串行 fail-fast** 执行，复用 `run_task`。
- 改 `scheduler/runner.py`：`run_task` 增加 `reraise: bool = False` 参数；默认 `False` 保持现有 asyncz 调度行为完全不变，重跑器传 `True` 让异常上抛以反映到 exit code。
- 新增 `tests/unit/test_rerun_task.py`：覆盖排序、fail-fast、未知 id 退出码、`reraise` 两条路径。

## Capabilities

### New Capabilities

- `task-rerun`: 手动补偿性重跑已注册定时任务的能力 —— 按 cron 触发先后排序、串行执行、失败即停（fail-fast），并以 exit code（0 成功 / 1 执行失败 / 2 参数或 id 错误）反馈结果。

### Modified Capabilities

无。`run_task` 加 `reraise` 参数是实现细节（默认行为不变），不构成 spec 级别的行为变更。

## Impact

- **代码**：`scripts/rerun_task.py`（新增）、`scheduler/runner.py`（改 1 个参数 + 1 行 `raise`）、`tests/unit/test_rerun_task.py`（新增）。
- **API / DB**：无变更，无 schema 迁移。
- **运行时**：重跑器是独立进程，不与 scheduler 调度进程耦合；执行行为与定时调度一致（同一 `run_task`），仅异常传播策略在手动场景下改为上抛。
- **运维**：提供标准化手动补偿入口，exit code 可被脚本/CI 直接消费。
