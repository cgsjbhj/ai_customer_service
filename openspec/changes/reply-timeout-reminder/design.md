# Design

## Context

- 地基已上线：`chat-incremental-stream`（5 分钟增量事件，占位消费者已打通 at-least-once 链路）、`room-binding` 统一绑定（`resolve_responders` 并集口径）、`wecom-app-push` 客户端（token 生命周期/2048 截断/单例，`app/core/wecom_app_client.py`）。
- 项目红线：Redis 多命令必须 Lua 原子；必须 POST；新模型必须注册 `models/__init__`；逻辑删。
- 用户锁定口径：阈值 900s 全局起步；单人→负责人、多人/部门→全员；同回合一次 + 多群聚合一条；有效回复=机器人或绑定员工；提醒范围=有绑定人的群。

## Goals / Non-Goals

- **Goals**：分钟级超时感知闭环（回合开闭 → 扫描 → 聚合推送）；控制中心最小集（开关+阈值热生效）。
- **Non-Goals**：收尾话术/意图过滤（报告离线口径不搬）；按群覆盖 UI（仅预留 JSON 存储）；值班时段（已退役）；提醒送达回执/重试队列（失败记日志，下轮回合不重发——同回合一次优先）。

## Decisions

### D1 回合状态：Redis Hash + ZSET 索引 + 双 Lua 脚本

- 键设计：`rt:turn:{roomid}` HASH（turn_id=首条客户消息 msgid、first_at 毫秒、excerpt、room_name、reminded 0/1）；`rt:open` ZSET（member=roomid，score=first_at）作开放回合索引；`rt:done:{roomid}` 关闭墓碑（TTL 600s）防重投重开。
- 脚本一 `reply_timeout_turn.lua`：`OP=open|customer|close`——`customer`（幂等开/归入）：墓碑或已有回合则 no-op，否则 HSET+ZADD+EXPIRE；`close`：读回合→DEL hash+ZREM+写墓碑；EXPIRE 取 `threshold*4` 上限 6h。
- 脚本二 `reply_timeout_scan.lua`：入参 now、threshold；`ZRANGEBYSCORE rt:open -inf (now-threshold)` 逐个查 `reminded==0` → 置 1 并收集返回（取出与标记原子，天然同回合一次）。
- 沿用 `app/core/lua_scripts/` 懒加载 + `RedisClient.execute_lua_script`；单测沿用既有 Lua 脚本测试模式（真实 Redis）。

### D2 消息分类与有效回复

- 事件 messages 按时间序处理；发送人经 `wecom_users` 批量解析 user_type：1=机器人、2=员工、3=客户、4=未知（视同客户侧）。
- 有效回复 = user_type=1 **或**（user_type=2 且 wx_user_id ∈ 该群绑定并集）；并集用 `RoomBindingRepository.resolve_responders([roomid])` 按事件批查（部门实时展开）。
- 乱序/迟到：墓碑去重同 turn_id 重开；不同 msgid 的迟到消息极端情况下重开新回合，属可接受噪音（at-least-once 重投间隔极短）。

### D3 扫描任务与推送

- `scheduler/reply_timeout/scan_task.py`：`@task(id="reply_timeout_scan", interval=60s)`，注册进 `_TASK_MODULES`（幂等注册/墓碑机制已有）。
- 流程：读动态配置（开关关→空转日志返回）→ 执行 scan Lua 得超时群 → `resolve_responders` 路由（无绑定群跳过并计数，与报告 unbound 治理对齐）→ 按员工 wx_user_id 聚合群列表 → 逐人 `get_wecom_client().send_markdown(to_user=[wx], ...)`（直接用客户端寻址，不走固定接收人的 `send_markdown_to_configured`）；单人失败记日志继续他人。
- 文案模板（markdown，2048 截断沿用）：标题「超时未回复提醒」+ 每群一行：群名 / 已等待 Xm / 最新问题摘要（≤30 字）。

### D4 动态配置：`system_configs` 表 + 每轮现读

- 模型：key（唯一）、value（TEXT JSON）、remark、updated_by、updated_at、is_deleted；alembic 迁移。
- 键：`reply_timeout.enabled`（默认 false）、`reply_timeout.threshold_seconds`（默认 900，接口层校验 ≥60）、`reply_timeout.room_overrides`（JSON 预留，扫描侧本期不读取）。
- 读侧无缓存：扫描每分钟读一次 DB，成本可忽略，换来改完即生效；未配置回落代码默认。
- 接口：POST `/system-configs/get|save`（认证；save 记录变更人）。

### D5 前端控制中心

- 路由 `console`（系统中心组内「控制中心」）：开关 NSwitch + 阈值 NInputNumber + 保存；卡片下方聚合「群绑定管理 / 员工管理」快捷入口（窄边界，无其他职能）。动效沿用 motion token 标准。

### D6 上线安全与回退

- `enabled` 默认 false：消费者照常维护回合状态（幂等、低成本，开启即生效），扫描空转不发推送。
- 回退：开关关即停；消费者异常 fail-loud 上抛（BaseConsumer 语义），不吞错。

## Risks / Trade-offs

- **Redis 为回合唯一存储**：Redis 故障丢开放回合 → 该批回合少提醒一轮（新客户消息会重开回合自愈）；不做持久化补偿，接受最终一致。
- **5 分钟采集粒度 vs 900s 阈值**：事件到达最坏延迟 5 分钟，实际提醒延迟 ∈ [阈值, 阈值+5min+1min扫描]，属业务可接受（对齐"分钟级感知"目标而非秒级 SLA）。
- **`rt:open` ZSET 无 TTL 索引项**：close 路径 ZREM + hash EXPIRE 双清理；进程崩溃残留由 hash 过期后扫描取不到字段自然过滤（scan Lua 对无 hash 的 member 顺手 ZREM 自愈）。

## Migration Plan

- alembic 新增 `system_configs` 表（纯新增，无数据迁移）；无其它 DDL。
- 上线顺序：部署（开关默认关）→ 控制中心开启 → 观察 → 调阈值。

## Open Questions

无（口径均为此前用户锁定；阈值精度取舍见 Risks）。
