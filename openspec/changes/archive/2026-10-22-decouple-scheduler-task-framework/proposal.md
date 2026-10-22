# 定时任务结构解耦：注册表 + 公共运行时

## Why

当前 `scheduler/scheduler.py::register_tasks` 把 3 个任务的 cron/id/name 硬编码 inline（新增任务要改两个文件），`_state["registered"]` 全局标志冗余，三个任务入口风格不统一（有的有 try/except 有的没有，日志格式各异，AsyncSessionLocal 生命周期各自管理），reclaim 模式在 report_task / summary_task 各写一遍。需要把调度层与任务运行时拆开，新增任务只需写一个模块。

## What Changes

- 新增 `scheduler/registry.py`：`TaskSpec` dataclass + `@task(...)` 装饰器 + `all_tasks()`；任务自描述 id/name/cron/coalesce/max_instances
- 新增 `scheduler/runner.py`：`TaskContext`（携带 `db: AsyncSession`）+ `run_task(spec)` 统一入口；负责 DB session 开闭、异常边界、结构化日志（开始/完成/失败 + 耗时）
- 新增 `scheduler/reclaim.py`：`reclaim_stale_generating(db, repo_cls, stale_after_hours=2)` 抽公共回收逻辑（report / summary 复用）
- 改造三个任务入口：
  - `chat_analysis/report_task.py::daily_chat_analysis_report(ctx)` 加 `@task` 装饰器，函数签名改为接收 `TaskContext`，用 `ctx.db` 替代自管 session，用 `reclaim_stale_generating` 替代 inline reclaim
  - `chat_summary/summary_task.py::daily_chat_summary(ctx)` 同上
  - `chat_sync/sync_task.py::daily_chat_sync(ctx)` 加 `@task`，函数签名改为接收 `TaskContext`；SDK/RSA/api 生命周期仍由任务体管理，但 session 不再自建
- `scheduler/scheduler.py` 瘦身：`register_tasks(scheduler)` 改为遍历 `all_tasks()` 调 `scheduler.add_task`（包裹 `run_task`）；删 `_state` 标志；`run_scheduler` 拆为 `build_scheduler()` + 启动逻辑
- `scheduler/__init__.py` 统一 import 三个任务模块以触发装饰器注册

## Capabilities

### New Capabilities

- `scheduler-task-framework`: 定时任务注册表（装饰器自描述）+ 公共运行时（TaskContext/DB 生命周期/异常边界/日志/ reclaim）

### Modified Capabilities

（无 — `openspec/specs/` 下无 scheduler 主 spec）

## Impact

- 后端新增 3 个文件（registry / runner / reclaim），改动 4 个文件（scheduler.py + 3 个 *_task.py）
- 任务业务逻辑（SDK 加载、解密、fetcher、persister、service.process_*）零修改
- 行为不变：cron 时间（sync 01:00、summary 03:00、analysis 03:00）、任务 ID、coalesce/max_instances=1/mistrigger_grace_time=300、replace_existing=True、timezone=Asia/Shanghai 全保留
- 兼容性：任务 ID 不变，RedisStore 中已有的持久化任务记录不受影响
- 测试：补单测验证 registry 装饰器、run_task 异常边界与日志、reclaim 公共函数
