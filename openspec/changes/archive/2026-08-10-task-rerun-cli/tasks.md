# Implementation Tasks

## 1. `run_task` 支持异常上抛

- [x] 1.1 `scheduler/runner.py`：`run_task` 增加 `reraise: bool = False` 参数；在 `except Exception` 记完日志后，`if reraise: raise`。默认 `False` 保持现有 asyncz 调度行为不变。
- [x] 1.2 核对 `run_task` 全部调用方（`scheduler/scheduler.py` 的 `register_tasks` 中 `args=(spec,)`），确认均不传 `reraise`、行为不受影响。

## 2. 重跑排序逻辑

- [x] 2.1 在 `scripts/rerun_task.py` 实现排序函数 `order_by_schedule(specs)`：排序键 `(int(hour), int(minute), registry_index)`；`hour`/`minute` 取自 `spec.trigger_args`（字符串转 int）；缺失键（interval 触发器）降级排到所有 cron 任务之后，彼此按注册序。返回新列表，不修改入参。
- [x] 2.2 提供按 id 选任务的辅助：从 `all_tasks()` 按 `spec.id` 匹配，未命中收集为「未知 id 列表」。

## 3. CLI 入口 `scripts/rerun_task.py`

- [x] 3.1 `argparse` 定义三个互斥模式：`--list`、`--task <id> [<id>...]`（`nargs="+"`）、`--all`；无任何模式或互斥冲突 → 打印用法 + exit 2。
- [x] 3.2 `--list` 模式：输出所有已启用任务的 id / 名称 / cron 触发时间，不执行任何任务，正常退出。
- [x] 3.3 主流程：`load_task_modules()` → 选任务（`--task` 按 id / `--all` 取全部）→ 未知 id 非空时打印可用清单 + exit 2 → `order_by_schedule()` 排序 → 打印执行计划（顺序 + 每个 id/名称）。
- [x] 3.4 串行执行循环：依次 `asyncio.run` 调 `run_task(spec, reraise=True)`；任一抛异常即 `break`（fail-fast）、打印 traceback、exit 1；全部成功 exit 0。
- [x] 3.5 `.env` 加载：确认 `import app.core` 时 settings 自动加载（与 `scripts/run_group_daily_chat_summary.py` 同机制），脚本无需额外 dotenv 调用。

## 4. 单元测试 `tests/unit/test_rerun_task.py`

- [x] 4.1 `run_task` 双路径：`reraise=False` 吞异常（任务函数抛错时 `run_task` 不抛）；`reraise=True` 抛出真实异常。
- [x] 4.2 `order_by_schedule`：cron 先后排序（01:00 先于 03:00）；同 cron 时刻按注册序 tie-break；interval（缺 hour/minute）降级排最后。
- [x] 4.3 fail-fast：构造三任务序列，第二个抛异常，断言第三个的函数未被调用。
- [x] 4.4 退出码：全部成功 0；执行失败 1；未知 id 2（且输出可用清单）；参数缺失/互斥 2。

## 5. 质量与验证

- [x] 5.1 `ruff format` + `ruff check`（backend 目录）无错误警告。
- [x] 5.2 `cd backend && .venv/bin/python -m pytest` 全量通过（含新增测试，无回归）。