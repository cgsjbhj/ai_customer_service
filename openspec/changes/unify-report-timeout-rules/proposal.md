# Proposal

## Why

日报超时判定目前读静态环境变量 `CHAT_ANALYSIS_TIMEOUT_SECONDS`（默认 900s），而超时回复提醒走控制中心动态配置（全局阈值 + 分人分档规则）。运营在控制中心调整阈值或分档规则后，提醒条数与日报超时数口径分裂、对不上账；日报的"多少分钟算超时"也无法在线调整，改一次要走改 env + 重启进程。

## What Changes

- 日报事件落库的超时判定（`is_timeout`）改为读控制中心**与超时提醒同一份**配置：
  - 全局默认阈值：`/system-configs/reply-timeout` 的 `threshold_seconds`（值域 60–3600s，默认 900）
  - 分人分档规则：`/system-configs/timeout-rules` 的规则集（负责人集合 + 阈值 + 群范围 + 生效时段），逐事件按负责人解析适用规则的最小阈值，无命中回落全局默认
- 判定语义对齐提醒规则引擎（复用 `reply_timeout_rules.resolve_tiers`）：范围命中（群名关键词 ∪ 群负责人）、生效时段按**问题消息时间**锚定（北京时间）、值班规则（type=duty）不参与日报判定、未绑定群回落全局默认
- 已回复事件按**实际回复人**档位判定；未回复事件按**群绑定负责人集合的最小档**判定（独占群单人即该人档位）
- 超时提醒的 `enabled` 开关**只控制提醒推送**，不 gating 日报超时统计（开关关闭日报照常记录）
- 历史口径采用**落库快照**：事件生成时按当时生效阈值判定并固化 `is_timeout`，阈值调整后历史报告数字不重算；所有读路径（超时清单、overview KPI、月报、导出、分享页）零改动
- `CHAT_ANALYSIS_TIMEOUT_SECONDS` 从日报判定路径退役（仅保留给离线脚本使用），注释标明
- 控制中心前端在超时配置处补充说明文案：该阈值与规则同时作用于超时提醒与日报超时统计（文案级改动，交互不变）

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-reply-timeout-metric`: 「单一超时阈值」需求的阈值来源由环境变量 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 改为控制中心动态配置（全局阈值 + 分人分档规则，与超时提醒同源同份）；新增落库快照口径需求（事件生成时按当时生效档位判定并固化，历史不重算）与提醒开关不 gating 日报的边界

## Impact

- **后端服务层**：`app/services/chat_analysis_report.py` 事件构建（`_build` 系列方法）超时判定入参改为动态解析；新增每轮报告生成时读取控制中心配置的取数逻辑
- **规则引擎复用**：`app/services/reply_timeout_rules.py`（`resolve_tiers` 纯函数，无改动，仅新调用方）
- **配置层**：`app/core/config.py` 中 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 注释更新（仅离线脚本使用）
- **不受影响**：`app/repositories/chat_analysis_report.py`、月报、导出、分享 HTML、所有 API 契约（`is_timeout` 仍为落库布尔快照，读侧零改动，无三层联动）
- **前端**：控制中心超时配置说明文案微调（可选）
- **部署注意**：上线前需核对生产 `.env.{APP_ENV}` 是否覆写过 `CHAT_ANALYSIS_TIMEOUT_SECONDS`，如有非 900 覆写需先在控制中心写入同值，避免上线即口径漂移
