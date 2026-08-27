# scheduler-task-removal Specification

## Purpose
停用调度任务的注销、Redis store 残留清理与恢复路径。

## Requirements
### Requirement: 停用任务不再注册

从 `_TASK_MODULES` 模块清单中移除的任务模块 SHALL 不再被调度器加载与注册；其 service/repository/models/测试代码 SHALL 保留（可通过加回清单恢复）。

#### Scenario: 停用后调度器不含该任务

- **WHEN** 调度器启动且 `scheduler.chat_summary.summary_task` 已从 `_TASK_MODULES` 移除
- **THEN** 任务注册表中不存在 id 为 `daily_chat_summary` 的任务，注册计数不含该任务

### Requirement: Redis store 残留任务清理

由于任务定义持久化于 RedisStore，`register_tasks` SHALL 在注册前对停用任务 id 清单（`_REMOVED_TASK_IDS`）中的每个 id 执行 `delete_task`（id 不存在时静默忽略），确保已停用任务在新版本部署后不再被触发。

#### Scenario: 部署后清理 Redis 残留任务

- **WHEN** Redis store 中存在旧版本写入的 `daily_chat_summary` 任务记录，新版本调度器启动执行 `register_tasks`
- **THEN** 该任务记录被从 store 删除，后续调度不再触发每日群聊摘要批处理

#### Scenario: 残留 id 不存在时安全跳过

- **WHEN** `_REMOVED_TASK_IDS` 中的 id 在 store 中不存在（已被清理过）
- **THEN** 清理逻辑静默跳过，不抛异常，不影响其他任务注册

### Requirement: 恢复路径

恢复已停用任务 SHALL 仅需两步：把模块路径加回 `_TASK_MODULES`，并从 `_REMOVED_TASK_IDS` 移除对应 id；无需修改任何业务代码。

#### Scenario: 恢复每日群聊摘要任务

- **WHEN** 运维把 `scheduler.chat_summary.summary_task` 加回 `_TASK_MODULES` 并从 `_REMOVED_TASK_IDS` 移除 `daily_chat_summary` 后重启调度器
- **THEN** 任务按原 cron（每日 03:00）重新注册并调度执行
