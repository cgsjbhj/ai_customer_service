# Proposal

## Why

超时提醒已在生产运行（2026-11-13 恢复），实测存在「是」等无实质诉求的客户消息在无人回复时照样触发提醒，形成噪音；而现行结束语白名单只能在控制中心手工录入，运营同学看到噪音提醒时没有就地沉淀过滤词的入口，词库也不可见全貌。需要「从超时记录一键沉淀过滤词 + 全量词库可见」的闭环。

## What Changes

- 超时记录页支持勾选事件行**直接加入过滤池**（单击勾选即入池，无二次确认弹窗）：取该事件首条客户消息内容作为过滤词
- 新增过滤词库视图：展示全部已有词条（预置结束语词库 + 自定义词条，区分来源），支持删除自定义词条
- 入池语义：词条以**完全匹配**模式进入既有 `reply_timeout.whitelist` 存储（与控制中心白名单同池同生效路径，幂等去重，热生效）
- 后端提供词条追加与词库查询接口（复用 system_configs 存储，无 DDL）

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `reply-timeout-reminder`: 「结束语白名单」requirement 扩展——词条可由超时记录勾选沉淀（完全匹配、幂等），词库全量可见；新增「超时记录过滤池」requirement（记录页勾选入池交互与接口契约）

## Impact

- **后端**：`app/api/endpoints/reply_timeout_events.py`（追加词条/词库查询端点）、`app/services/system_config_service.py`（白名单追加与查询方法）、`app/schemas/system_config.py`；单测 + 集成测试
- **前端**：`frontend/src/views/timeout-records/TimeoutRecordsView.vue`（勾选列 + 词库入口）、`frontend/src/api/modules/reply-timeout.ts`；vitest
- **存储**：无 DDL，词条存于 `system_configs.reply_timeout.whitelist`
- **兼容**：既有白名单条目格式不变；预置词库只读展示不可删
