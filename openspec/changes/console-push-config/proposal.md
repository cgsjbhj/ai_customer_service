# Proposal

## Why

两个生产问题/诉求（2026-10-28）：

1. **超时提醒推送群名陈旧**：群改名（如 `Z（贝）…`→`1Z（高）…`，负责人交接）后，推送仍显示旧名——接收人以为"收到了不属于自己的消息"（实证：roomid `wr1_nqBgAAAX33Znxae9zSOcE5CIeWcQQ` rooms 表 8-19 已是新名、绑定张志高正确，推送却带旧名"Z（贝）"）。路由无误，纯展示数据源错了：回合 hash 的 room_name 取自事件载荷（采集侧群名缓存），与 rooms 主数据脱节。
2. **报告推送收件人治理**：企微应用可见范围将全员放开（单一应用方案），日报/月报推送收件人目前写死环境变量 `WEWORK_BOT_RECEIVERS`（=仅管理员），需收进控制中心动态维护（热生效），否则全员放开后无治理入口。

## What Changes

- **群名实时化（bugfix）**：超时提醒推送前按 roomid 批量读 rooms 主数据最新群名，回合 hash 内的 room_name 降级为兜底（群不存在于 rooms 时使用）
- **报告推送配置中心化**：新增 `report_push.enabled`（收编 `REPORT_SHARE_AUTO_PUSH` 环境变量语义）与 `report_push.receivers`（wx_user_id 列表）动态配置；未配置时回落既有环境变量值（兼容上线，不断流）
- **日报/月报推送改读动态配置**：`share_push_task`（每日 08:30）与月报推送的收件人/开关经 `SystemConfigService` 读取
- **控制中心新增「报告推送」卡片**：开关 + 接收人多选（在职员工列表），保存即时生效（下一轮任务读取）

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `reply-timeout-reminder`: 「多群聚合推送」需求补充群名实时性约束——推送展示群名以 rooms 主数据为准
- `system-config`: 「超时配置项」扩为「配置项集」——新增报告推送开关与接收人配置项（含回落语义）

## Impact

- **后端**：`app/services/reply_timeout_remind.py`（群名刷新）、`app/services/system_config_service.py`（新配置键 + 类型化读取）、`scheduler/chat_analysis/share_push_task.py` 与月报推送调用点（改读动态配置）、`app/api/endpoints/system_configs.py`（报告推送 get/save 接口）
- **前端**：ConsoleView 新增「报告推送」卡片（开关 + 员工多选）
- **不做**：不新建企微应用、不动可见范围（用户后台操作）、不改超时提醒路由逻辑（实证无误）
- **兼容**：report_push 未配置时行为与现状完全一致（env 值）；上线零迁移（system_configs 表已就位）
