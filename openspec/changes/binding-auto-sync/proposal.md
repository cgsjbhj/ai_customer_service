# Proposal

## Why

2026-10-28 超时提醒事故（错发+骚扰）暴露的根因链：**这个组织的责任人真值写在群名代号里**（换人=改群名，如 `Z（贝）…`↔`1Z（高）…` 表示交接），但系统侧两处脱节：

1. **群改名不回流**：`daily_member_sync` 每日拿到最新群名却只写 wecom_users，`rooms.room_name` 自注册后永不更新
2. **绑定不跟手**：`room_bindings` 是人工快照，改名（交接）后绑定漂移——提醒发错人、报告归因错人

## What Changes

- **群名回流双通道**：① `daily_member_sync` 顺手把 group_detail 最新名写回 rooms（全量已知群、日级）；② 增量消费者发现事件 room_name 与 rooms 不同即更新（当日活跃群、分钟级）
- **推断规则可配置**：代号→负责人映射收进控制中心（`binding_sync.rules`）——支持**单人或多人**（如新架构前缀=5 人、某代号=2 人共担）；新人入职即可自助添加代号；未配置时回落内置默认规则集（2026-10-26 全量 4525 群验证过的精度）；规则含「括号代号」与「群名前缀」两类
- **每日检查任务**：每天按当前生效规则全量比对群绑定（02:30，排在 01:05 群名回流之后）；群名变更实时触发单群比对
- **绑定变更审核页（新增页面）**：检测到"群名变更 → 推断负责人变化"时不直接改数，生成**待审提案**（群、旧名→新名、现绑定→推断绑定、规则依据）；管理员在审核页**同意即在系统中直接更新绑定关系**（走既有保存语义含 owner 快照），拒绝留痕
- **三档模式**：`binding_auto_sync.mode = off | review | auto`，默认 **review**（全部进审核）；auto 为可选档（高置信免审直改，供信任成熟后切换）
- **审计与摘要**：每次应用/拒绝记结构化日志；每日摘要（待审数/已应用/已拒绝/未知代号清单）推送管理员（复用报告推送通道）

## Capabilities

### New Capabilities

- `binding-sync`: 群名保真回流 + 可配置推断规则 + 每日检查与变更提案 + 审核应用与模式开关的统一行为约束

### Modified Capabilities

（无——room-binding 保存语义不变，审核应用走同一 service 入口）

## Impact

- **后端**：`member_sync`（名回流）、`chat_incremental_consumer`（名回流+实时触发）、`app/services/binding_sync.py`（新：规则引擎+提案服务）、`system_config_service`（mode/rules 键）、`app/models/binding_change_proposal.py` + alembic 新表、`app/api/endpoints/binding_sync.py`（提案 list/approve/reject + 规则 get/save）、`scheduler/binding_sync/sync_task.py`（02:30）
- **前端**：**新页面**「绑定变更审核」（系统中心）；控制中心新增「绑定维护规则」卡片（规则增删改 + 模式切换）
- **不做**：历史报告回溯；部门绑定推断（0 例）；auto 档默认关闭（成熟后手动切）
- **依赖**：console-push-config（摘要推送接收人）；归档顺序：reply-timeout-reminder → console-push-config → binding-auto-sync
