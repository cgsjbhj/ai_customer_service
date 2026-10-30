# Design

## Context

- 事故实证：群改名（交接）后 rooms 名不回流、绑定快照漂移 → 提醒错发 + 报告归因错。
- 组织约定：**群名代号 = 责任人真值**；10-26 全量分析（4525 群）验证了默认规则集精度。
- 用户补充（2026-10-28）：①规则须可配置（新人入职可加，支持单人/多人）；②变更经**审核页**由管理员同意后应用——不做无感知直改。
- 既有资产：`replace/save_room_bindings` 单源保存语义、system_configs 动态配置、报告推送通道（console-push-config 在建）、员工在职校验（StaffRepository）。

## Goals / Non-Goals

- **Goals**：群名保真回流；规则配置化（控制中心 CRUD）；每日检查 + 实时触发 → 待审提案；审核页同意即应用；三档模式；审计摘要。
- **Non-Goals**：历史报告回溯；部门绑定推断；auto 档默认开启（默认 review）；规则版本历史。

## Decisions

### D1 群名回流（同前，两处小改）

`member_sync` 回写 rooms（日级全量）+ 消费者事件名回写（分钟级活跃群）；仅变化时写。回流后事件名/rooms/推送名三方收敛（reply-timeout-reminder 6.1 依赖此落地）。

### D2 规则模型与存储

- 存储：`binding_sync.rules`（system_configs JSON）——数组元素 `{type: "code"|"prefix", pattern: str, staff_wx_ids: [..]}`。
  - `code`：括号内代号（含 `ZQ/FQ/ZK（X）` 内码与 `AI录单*` 后缀的归一化表达）；命中即该群绑定=负责人集合。
  - `prefix`：群名前缀（`【央厨】`/`【新架构`/`【观麦轻巧×` 等已含变体语义的前缀串）。
- 默认集：代码内置常量 `DEFAULT_RULES`（10-26 验证集：21 单字代号 + 4 AI/ka 内码 + AI录单×4 + 多前缀→新架构5人 + 新架构 5 人=多人规则）。`binding_sync.rules` 未配置回落默认；控制中心提供「载入默认规则」按钮（拉平到可编辑状态）。
- 校验：保存时逐 wx_id 查在职 staffs，任一非法整体拒绝（400，列出非法账号）；去重排序后落库。
- 新人流程：员工管理入职 → 控制中心加规则（代号→该员工）→ 次日检查生效。

### D3 提案模型与检测服务

- 新表 `binding_change_proposals`（alembic）：roomid、old_room_name、new_room_name、current_binding(JSON: [{type,wx,name}])、inferred_binding(JSON)、rule_desc、source（daily/rename/auto）、status（pending/approved/rejected）、created_at、decided_by、decided_at；同群 pending 唯一（部分唯一索引）。
- `app/services/binding_sync.py`：
  - `infer_binding(room_name, rules) -> Optional[(staff_wx_ids, rule_desc)]` 纯函数（归一化：剥 🌟、全/半角括号、`cX` 清洗；前缀优先于代号）。
  - `check_room(db, roomid, old_name, new_name, mode)`：回流改名钩子调用（review 档产提案）。
  - `sync_all(db, mode)`：每日 02:30 全量（排 member_sync 后）；auto 档直接应用并落 auto 来源提案。
  - 未知代号（括号 1-2 字未命中）计数入当日摘要。

### D4 审核应用与接口

- `app/api/endpoints/binding_sync.py`（POST）：
  - `/binding-sync/proposals/list`（分页 + status 过滤）
  - `/binding-sync/proposals/decide`（id + action approve/reject；approve 内部走 `save_room_bindings` 同语义——校验/替换/owner 快照——同事务更新提案状态与决策人）
  - `/binding-sync/rules/get|save`（含「载入默认」经 save 传默认集实现，前端按钮拼装）
  - `/binding-sync/status`（模式 + 上次运行摘要）
- 审计：loguru 结构化（roomid/old/new/action/by/source）。

### D5 前端

- **新页面** `views/binding-sync/BindingSyncReviewView.vue`（路由 `binding-sync-review`，系统中心）：待审列表（NDataTable：群/旧名→新名/现绑定→推断/依据/来源）+ 同意/拒绝（NPopconfirm）+ 动效 token 标准；顶部摘要条（待审/今日已应用/未知代号数）。
- 控制中心新增「绑定维护」卡片：模式三档 NRadioGroup + 规则维护入口（跳审核页 Tab 或内嵌抽屉编辑规则——v1 用**抽屉**：规则表格 + 新增行（类型/模式/员工多选）+ 载入默认按钮）。

### D6 任务与摘要

- `scheduler/binding_sync/sync_task.py`：02:30 `binding_sync_check`（sync_all）+ 02:35 `binding_sync_digest`（摘要 markdown：新增待审/已应用/已拒绝/未知代号 top 清单 → `get_report_push_config()` 接收人）。
- 模式 `binding_auto_sync.mode`（off/review/auto，默认 review）控制 sync_all 与改名钩子行为。

## Risks / Trade-offs

- **规则误配**（如代号配错人）→ 批量错误提案：审核制天然拦截（默认 review）；auto 档不默认开。
- **提案积压**：每日摘要催办 + 审核页一键处理；同群 pending 唯一防重复。
- **事件名偶发抖动**：回流会被下一次纠正；提案在名再次变化时以最新名为准（重复检测幂等：同群 pending 存在则更新该提案而非新建）。

## Migration Plan

- 新迁移：`binding_change_proposals` 表（纯新增）。部署默认 review 模式 → 次日 02:30 首跑即产出全量漂移提案（≈10-26 分析 68 处 + 本次交接）→ 审核页批量核对。

## Open Questions

无。
