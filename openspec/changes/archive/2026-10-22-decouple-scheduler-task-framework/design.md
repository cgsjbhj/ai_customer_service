# 设计：定时任务结构解耦

## Context

`scheduler/scheduler.py` 现把三件事揉在一起：调度器配置（store/executors/task_defaults）+ 任务注册（硬编码 3 个 inline add_task）+ 启动阻塞。三个任务模块（`chat_sync/sync_task.py`、`chat_summary/summary_task.py`、`chat_analysis/report_task.py`）入口风格各异：
- sync_task：try/except/finally + 手动 session + api.close()
- report_task / summary_task：`async with AsyncSessionLocal() as db` + 自调 `repo.reclaim_stale_generating(...)`
- 没有统一的「任务失败」日志格式；asyncz 内部异常处理不可观测

## Goals / Non-Goals

**Goals:**
- 加任务 = 只写一个模块（`@task` 装饰器自描述元数据），无需改 `scheduler.py`
- 公共运行时统一：DB session 生命周期、异常边界、结构化日志、reclaim 模式
- scheduler.py 只剩调度器配置 + 注册遍历 + 启动

**Non-Goals:**
- 不动任务业务逻辑（SDK / crypto / fetcher / persister / service.process_*）
- 不改 cron 时间表
- 不引入 settings 驱动的 cron 配置（YAGNI，硬编码 + 装饰器已够灵活）
- 不重命名任务 ID（兼容 RedisStore 已持久化记录）

## Decisions

### D1：装饰器注册表 vs 静态 TASKS 列表

选装饰器：每个任务函数旁直接声明元数据，加任务零修改 scheduler.py。
```python
@task(id="daily_chat_analysis_report", name="每日聊天记录分析报告", hour="3", minute="0")
async def daily_chat_analysis_report(ctx: TaskContext) -> None: ...
```
装饰器只把 `(func, spec)` 推入模块级 `_REGISTRY` 列表，函数本身仍可直接调用（向后兼容现有 import）。

### D2：TaskContext 只携带 db

```python
@dataclass
class TaskContext:
    db: AsyncSession
```
不引入回调/事件总线等更复杂抽象（YAGNI）。三个任务都需要 DB；若未来出现无 DB 任务，`@task(needs_db=False)` 跳过 session 包装。

### D3：runner 拥有 session 生命周期

```python
async def run_task(spec: TaskSpec) -> None:
    started = monotonic()
    logger.info("定时任务开始: id=%s name=%s", spec.id, spec.name)
    try:
        if spec.needs_db:
            async with AsyncSessionLocal() as db:
                await spec.func(TaskContext(db=db))
        else:
            await spec.func(TaskContext(db=None))
        logger.info("定时任务完成: id=%s elapsed=%.2fs", spec.id, monotonic() - started)
    except Exception:
        logger.exception("定时任务失败: id=%s elapsed=%.2fs", spec.id, monotonic() - started)
```
异常吞掉不上抛——asyncz 内部虽有异常处理但日志格式不可控，统一在这里输出结构化失败日志。

### D4：reclaim 抽公共函数

report_task 与 summary_task 都调 `<Repo>.reclaim_stale_generating(utcnow - 2h)`。抽：
```python
async def reclaim_stale_generating(db, repo_cls, stale_after_hours=2):
    repo = repo_cls(db)
    reclaimed = await repo.reclaim_stale_generating(
        datetime.now(timezone.utc) - timedelta(hours=stale_after_hours)
    )
    if reclaimed:
        await db.commit()
    return reclaimed
```
sync_task 不参与（无 reclaim 概念）。

### D5：scheduler.py 瘦身

`register_tasks(scheduler)` 改为遍历 `all_tasks()`：
```python
def register_tasks(scheduler):
    for spec in all_tasks():
        scheduler.add_task(
            partial(run_task, spec),
            trigger=spec.trigger, id=spec.id, name=spec.name,
            replace_existing=True,
            **spec.trigger_args,
        )
```
删 `_state` 标志：`replace_existing=True` 让多次注册幂等，全局标志是冗余。

`run_scheduler` 拆为 `build_scheduler()`（返回 scheduler 但不启动）+ `run_scheduler()`（启动 + 阻塞），便于单测。

## Risks / Trade-offs

- [任务函数签名从 `() -> None` 改为 `(ctx) -> None`，破坏直接调用] — 现有代码只在 scheduler.py 注册时引用，scripts/* 可能直接调用。需检查并同步更新
- [run_task 吞异常可能掩盖问题] — 日志用 `logger.exception` 记完整 traceback，可观测性反而提升
- [RedisStore 中已持久化的旧任务记录] — 任务 ID 不变，replace_existing=True 会覆盖触发器，无影响

## Migration Plan

代码上线即可，无 DB / 配置变更。下次调度进程重启自动用新注册流程。

## Open Questions

（无）
