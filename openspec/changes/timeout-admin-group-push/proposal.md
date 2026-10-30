# Proposal

## Why

对齐 SS（微盛·企微管家「回复超时记录」）超时推送能力的最后一块：**内部群聊机器人推送管理群（团队监控）**。SS 语义：超时规则可绑定 webhook 机器人，员工超时提醒同时推送到内部管理群，管理团队实时掌握服务响应情况。我们当前（v1 + reply-timeout-rules 规划）只推负责人本人（企微应用推送），管理侧无感知通道。

## What Changes

- **管理群同步推送**：每轮扫描产生的超时提醒，除按人推负责人外，**汇总为一条 digest 推送到内部管理群**（企微群机器人 webhook，markdown：本轮全部超时群 × 负责人 × 等待时长 × 摘要）
- **规则级开关**：每条超时规则可配置 `推管理群` 标记（对齐 SS"规则绑定机器人"）；未标记的规则只推本人
- **配置项**：`reply_timeout.admin_group.enabled`（总开关，默认关）+ `reply_timeout.admin_group.webhook_url`（群机器人地址，管理后台复制）；控制中心维护，热生效
- **失败语义**：webhook 推送失败仅记日志，**不影响负责人个人推送**（个人提醒是主链路）；单轮一条 digest 不触群机器人频控（20 条/分钟远未及）
- **发送器**：新增企微群机器人 webhook 发送器（httpx 异步 POST markdown），项目内首个出站 webhook 通道，独立于企微应用推送客户端

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `reply-timeout-reminder`: 新增「管理群同步推送」需求（digest 聚合、规则级开关、失败隔离）
- `system-config`: 「超时配置项」补充管理群推送配置键（开关 + webhook 地址校验）

## Impact

- **后端**：`app/core/wecom_webhook_client.py`（新：群机器人 markdown 发送器，进程内单例/复用 httpx）、`reply_timeout_remind.py`（本轮 digest 聚合 + 规则级标记过滤 + 发送）、`system_config_service.py`（admin_group 键 + webhook URL 格式校验）、scanner 接线、`/system-configs/timeout-rules` 规则结构加 `push_admin_group` 字段
- **前端**：控制中心「超时提醒」卡片加管理群推送开关 + webhook 地址输入；规则编辑抽屉加「推管理群」开关
- **不做**：管理群消息的@指定人（webhook mentionedList 可 v2）；多管理群多 webhook（v2 数组化）；管理群消息与记录页联动
- **依赖**：reply-timeout-rules（规则引擎/按人提醒为其基座）；归档顺序顺延至其后
