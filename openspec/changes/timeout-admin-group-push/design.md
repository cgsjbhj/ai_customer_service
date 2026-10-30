# Design

## Context

- SS 对齐最后一块：内部管理群机器人推送（团队监控）。个人企微应用推送链路 v1 已上线（事故后关闭，待绑定清账后重开）。
- 基座：reply-timeout-rules（规则引擎/按人提醒/事件落库）为本变更前置——规则上的 `push_admin_group` 标记随规则集存储。
- 项目现状：出站 webhook 为首个（入站 webhook 有鉴权管线；出站无既有封装）。

## Goals / Non-Goals

- **Goals**：群机器人 webhook 发送器；每轮 digest 聚合（按规则标记过滤）；配置与控制中心维护；失败隔离。
- **Non-Goals**：@指定人（mentionedList v2）；多 webhook（v2 数组）；digest 与记录页联动；webhook 发送重试（失败记日志即止——群机器人无回执语义，重试易重复）。

## Decisions

### D1 发送器 `app/core/wecom_webhook_client.py`

- `send_group_markdown(webhook_url, content)`：httpx.AsyncClient 单例复用（懒加载 + close 钩子对齐 wecom_app_client 模式）；POST `{msgtype: "markdown", markdown: {content}}`；非 200/errcode≠0 记 warning 返回 False（不抛——失败隔离语义）。
- 2048 内容截断同应用推送口径（群机器人 markdown 上限 4096 字节，取 4000 余量）。

### D2 digest 聚合与规则过滤

- `route_and_push` 扩展：每条提醒记录 `(rule_name, push_admin_group)`；个人推送循环不变；循环后收集标记为 True 的条目 → `build_admin_digest(items)`：标题「超时未回复（本轮 N 条）」+ 每行 `群名 | 负责人 | 等待 Xm | 摘要 | 规则`。
- 发送时机：本轮提醒全部处理完（含个人推送失败者）后一次发送；无标记条目则不发。
- 管理群配置由 scanner 每轮读入传入（enabled + url），关闭/地址空直接跳过。

### D3 配置与接口

- 键：`reply_timeout.admin_group`（JSON `{enabled: bool, webhook_url: str}`）；`SystemConfigService.get_admin_group_config()/save_admin_group_config()`（https:// 前缀校验 + 热生效）。
- 规则结构扩展：`/system-configs/timeout-rules` 元素加 `push_admin_group: bool = false`（存量规则缺省即 false，向后兼容）。
- 接口：`/system-configs/timeout-admin-group/get|save`。

### D4 前端

- 控制中心「超时提醒」卡：新增 管理群推送 NSwitch + webhook 地址 NInput（保存校验反馈）。
- 规则编辑抽屉：新增「推管理群」NSwitch 列。

### D5 测试

- 发送器：httpx mock（成功/非 200/errcode≠0/异常→False 不抛）。
- remind 层：标记过滤（进/不进 digest）、digest 聚合行、webhook 失败不影响个人（PushRecorder + webhook 双替身）、开关关零发送。
- 配置：地址校验拒绝；集成测试 get/save。

## Risks / Trade-offs

- **webhook 地址泄露风险**（等同密钥）：存 system_configs（库内），控制中心输入框密码态展示；文档提示管理后台获取。
- **群机器人频控**（20 条/分钟）：每轮一条 digest，分钟级扫描上限即 ≤1 条/分钟，安全。
- **规则标记语义**：标记只影响管理群 digest，不影响个人推送与落库——文档明确。

## Migration Plan

零迁移（复用 system_configs；规则 JSON 加可选字段自然兼容）。部署默认关。

## Open Questions

无。
