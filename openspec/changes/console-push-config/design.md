# Design

## Context

- 企微应用可见范围将全员放开（用户后台操作，单一应用方案）；"发给谁"的治理全部收进控制中心。
- 超时提醒路由实证无误（绑定驱动）；本变更不动路由。
- `system_configs` 动态配置基建已上线（表/服务/接口/页面）；`reply-timeout-reminder` 变更已部署未归档。
- 报告推送现状：`share_push_task`（日报 08:30）与月报推送经 `send_markdown_to_configured` 读环境变量 `REPORT_SHARE_AUTO_PUSH` / `WEWORK_BOT_RECEIVERS` / `WEWORK_BOT_TAGS`。

## Goals / Non-Goals

- **Goals**：报告推送开关+接收人配置中心化（热生效、回落兼容）；控制中心补「报告推送」卡片。
- **Non-Goals**：不新建企微应用/不动可见范围；不动超时提醒路由；标签推送（totag）本期不进配置中心（回落 env 原值）；群名陈旧 bugfix 不在本变更（归 reply-timeout-reminder 开放变更内修订，见该变更 6.1）。

## Decisions

### D1 配置键与回落语义

- `report_push.enabled`（bool）与 `report_push.receivers`（wx_user_id 列表）。
- 读取顺序：system_configs 有值用之 → 未配置回落 settings（`REPORT_SHARE_AUTO_PUSH` / `WEWORK_BOT_RECEIVERS`）→ 均无则任务跳过（记日志）。
- 类型化封装 `SystemConfigService.get_report_push_config() -> ReportPushConfig(enabled, receivers)`；异常值（非 bool/非列表）回落 env 并记 warning。

### D2 推送任务改造

- `share_push_task` 与月报推送：任务入口先读 `ReportPushConfig`；开关关闭 → 跳过；开 → 以 `receivers` 调 `WecomAppClient.send_markdown(to_user=receivers)`（不再走 `send_markdown_to_configured` 的 env 固定接收人；`WEWORK_BOT_TAGS` 语义保留：receivers 为空且 env TAGS 非空时沿用标签——避免上线即丢标签接收人）。
- 校验：保存接口对 receivers 逐个校验在职存在（StaffRepository），非法账号整体拒绝（AppException 400，提示具体账号）。

### D3 接口与前端

- POST `/system-configs/report-push/get|save`（认证；save 记变更人）。
- ConsoleView 新增「报告推送」卡片：NSwitch + 在职员工多选（复用 RoomBindingsDrawer 同款 NSelect 多选交互与动效 token），保存后 message 反馈。员工列表加载复用 staff API（page_size 100）。

### D4 变更间关系与归档顺序

- 本变更 MODIFIED `system-config` 的需求文本基于 `reply-timeout-reminder`（未归档）的 ADDED 版本——**归档顺序必须：reply-timeout-reminder 先、console-push-config 后**，否则主 spec 校验失败。已在两变更 tasks 标注。

## Risks / Trade-offs

- **标签接收人语义**：receivers 配置后 totag 不再携带（同一条消息 touser+totag 语义变为仅 touser）；文档注明「配置 receivers 即接管收件人」。
- 可见范围全员放开后，任何配置错误影响面变大——保存侧校验 + 控制中心即时回显兜底。

## Migration Plan

零迁移（复用 system_configs 表）；部署即兼容（未配置回落 env，行为不变）。

## Open Questions

无。
