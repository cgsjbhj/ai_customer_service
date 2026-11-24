# Proposal

## Why

日报超时判定目前读静态环境变量 `CHAT_ANALYSIS_TIMEOUT_SECONDS`（默认 900s），无法在线调整，改一次要走改 env + 重启进程。超时提醒已有控制中心动态配置（全局阈值 + 分人分档规则），但**提醒与超时是两个概念**：提醒的 10 分钟只是催办（"该回了"），不代表 10 分钟就算超时；日报的"多少分钟算超时"需要有自己独立的、可在线调整的口径。

## What Changes

- 新增**日报超时独立配置**（与提醒配置完全独立的两套，互不影响）：
  - 全局默认阈值：`report_timeout.threshold_seconds`（值域 60–3600s，缺省或非法回落 900）
  - 分人分档规则集：`report_timeout.rules`（结构与提醒规则同构：负责人集合 + 阈值 + 群范围（群名关键词 ∪ 群负责人）+ 生效时段；**不含值班类型、不含通知对象、不含白名单**）
- 判定机制复用既有规则引擎（`reply_timeout_rules.resolve_tiers`）：逐事件按负责人解析适用规则的最小阈值，无命中回落全局默认
- 逐事件生效阈值解析规则（与提醒侧同构语义）：
  - 已回复事件按**实际回复人**档位判定；未回复事件按**群绑定负责人集合的最小档**判定（独占群单人即该人档位）
  - 生效时段按**问题消息时间**锚定（北京时间）；未绑定群回落全局默认
- 历史口径采用**落库快照**：事件生成时按当时生效阈值判定并固化 `is_timeout`，阈值调整后历史报告数字不重算；所有读路径（超时清单、overview KPI、月报、导出、分享页）零改动
- **提醒配置零改动**：提醒的 `reply_timeout.*` 键、开关、规则、白名单不受本变更影响；提醒开关/阈值调整不影响日报统计，反之亦然
- `CHAT_ANALYSIS_TIMEOUT_SECONDS` 从日报判定路径退役（仅保留给离线脚本使用），注释标明
- 控制中心新增「日报超时统计」配置区（全局阈值 + 分档规则抽屉），并在提醒配置处澄清文案：提醒阈值仅控制催办推送，不影响日报超时口径

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-reply-timeout-metric`: 「单一超时阈值」需求的阈值来源由环境变量 `CHAT_ANALYSIS_TIMEOUT_SECONDS` 改为日报超时独立配置（全局阈值 + 分人分档规则，与提醒配置相互独立）；新增落库快照口径需求（事件生成时按当时生效档位判定并固化，历史不重算）

## Impact

- **后端服务层**：`app/services/system_config_service.py` 新增日报超时配置键与读写方法（复用提取的规则结构校验）；`app/services/chat_analysis_report.py` 事件构建的超时判定改为读日报超时配置
- **规则引擎复用**：`app/services/reply_timeout_rules.py`（`resolve_tiers` 纯函数 + 新增 `resolve_report_threshold_seconds`，无第二套范围/时段判定）
- **API 层**：`app/api/endpoints/system_configs.py` 新增 `/system-configs/report-timeout/*` 四个端点（get / 阈值 save / 规则 get / 规则 save）
- **不受影响**：`app/repositories/chat_analysis_report.py`、月报、导出、分享 HTML、提醒侧全部代码与配置、所有既有 API 契约（`is_timeout` 仍为落库布尔快照，读侧零改动）
- **前端**：控制中心新增「日报超时统计」卡片与分档规则抽屉；提醒卡片文案澄清
- **部署注意**：上线前需核对生产 `.env.{APP_ENV}` 是否覆写过 `CHAT_ANALYSIS_TIMEOUT_SECONDS`，如有非 900 覆写需先在控制中心「日报超时统计」写入同值，避免上线即口径漂移
