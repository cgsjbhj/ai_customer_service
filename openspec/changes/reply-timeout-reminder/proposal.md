# Proposal

## Why

客户消息超时未回复目前只能靠 T+1 日报发现（承认率口径已随统一绑定重构修复），时效内无人感知。增量消息事件流（5 分钟级）与统一绑定口径均已上线，具备实时提醒的全部地基；业务目标是客户消息超过回复时效（900s 起步，可配置）未获有效回复时，企微**应用**推送提醒群负责人。

## What Changes

- **回合状态机**（Redis + Lua 原子，遵循项目多命令 Lua 红线）：客户侧消息开启回合（同群同时至多一个开放回合），有效回复闭合回合，TTL 兜底防泄漏
- **消费者实装**：`ChatIncrementalConsumer` 从占位逻辑升级为超时提醒处理——消息分类（客户/员工/机器人）→ 状态机更新；保留事件契约校验与 at-least-once 幂等
- **超时扫描任务** `reply_timeout_scan`（每分钟 interval）：Lua 原子取「超时且未提醒」回合并置已提醒（同回合只提醒一次的原子保证）
- **提醒路由与聚合**：单人绑定→负责人；多人/部门→全员（复用统一绑定 resolve，部门实时展开）；**按人聚合多群一条**企微应用 markdown 推送（复用 `wecom-app-push` 客户端，2048 截断沿用）
- **有效回复口径**：机器人（user_type=1）或绑定并集内员工（user_type=2）的回复即闭合——与报告配对算法同源的在线简化版（按用户锁定口径）
- **控制中心最小集**：`system_configs` 动态配置表 + 接口 + 前端页面（`reply_timeout.enabled` 全局开关、`reply_timeout.threshold_seconds` 默认 900，扫描每轮热读取；预留按群覆盖存储不启用 UI）
- **上线安全**：提醒默认关闭（enabled=false），控制中心开启后生效

## Capabilities

### New Capabilities

- `reply-timeout-reminder`: 回合状态机、超时判定、同回合一次提醒、路由与多群聚合推送的统一行为约束
- `system-config`: 控制中心动态配置——键值存取、热生效、超时配置项与窄边界页面

### Modified Capabilities

- `chat-incremental-stream`: 「占位消费者行为」需求升级为实装消费者（契约校验与幂等保留，占位日志替换为超时处理）

## Impact

- **后端**：`consumer/chat_incremental_consumer.py`（实装）、`app/core/lua_scripts/`（回合状态机脚本 ×2）、`scheduler/reply_timeout/scan_task.py`（新）、`app/services/reply_timeout_*.py` + `app/repositories/system_config.py`（新）、`app/models/system_config.py`（新表，alembic 迁移）、`app/api/endpoints/system_configs.py`（新）、配置项进 `config.py`
- **前端**：控制中心页（配置编辑 + 绑定/员工管理入口）、路由/导航
- **不做**：收尾话术/意图过滤（报告侧离线口径，在线版保持简单）；值班时段（已随统一绑定退役）；按群覆盖 UI（仅预留存储）
- **回退**：`reply_timeout.enabled=false` 一键停用；消费者处理异常 fail-loud（不吞），整体可回退占位版本
