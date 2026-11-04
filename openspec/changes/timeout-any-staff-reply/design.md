# Design

## Context

现行"仅绑定人回复才算"的两处判定点（探索结论）：

- **报告配对**：`chat_analysis_report.py:_build_events`（:1060-1074）把绑定并集作为 `bound_responder_user_ids` 传入 `chat_analysis_pairing.pair()`，`_is_valid_reply`（:148-157）在绑定模式下只认并集内员工（机器人无条件有效——:72-73/:155 注释声称"机器人回复被忽略"与实现不符，属文档性 bug）；非绑定员工回复被跳过、继续向后扫描，常以 `unanswered` 收尾。
- **回合闭合**：`reply_timeout_processor.py:88` 分类条件 `机器人 or (员工且 ∈ 绑定并集)`；非绑定员工进 `ignored_staff`（:93-94），回合保持开放直至扫描超时；闭合后 `_mark_events_replied`（:99-124）回填该群 pending 记录为已回复。

归因现状（**不改**）：员工时效已按实际回复人聚合（`attribution_strategy.py`，exclusive 未回复归 `assigned_staff_id`、shared 未回复归团队）；提醒路由与 `ReplyTimeoutEvent.staff_wx_id` 均为绑定人（`reply_timeout_remind.py:233-289`）；超时清单/KPI/导出/分享页全部由事件表驱动。

## Goals / Non-Goals

**Goals:**

- 任一员工回复即结束等待（配对终点 + 回合闭合两处同步放开）。
- 替回回合"三不"：不提醒、记录移除、不进任何统计（事件层剔除，消费方零改动继承）。

**Non-Goals:**

- 提醒路由、分档规则、事件归属绑定人的逻辑（不动）。
- 未绑定群处理（维持现状：事件照常产出、提醒照常跳过）。
- 员工时效聚合算法、KPI/清单/导出/分享页代码（输入收窄后自动继承）。
- 撤回已发送的提醒消息（企微无此能力，接受）。

## Decisions

### D1 配对侧：终点放开 + 事件层剔除替回回合

`_build_events` 不再把绑定并集作为过滤参数传入 `pair()`（`_is_valid_reply` 的绑定分支随之失效，参数保留或删除以最小 diff 为准）；配对终点变为首条我方侧回复（机器人或任一员工）。随后在 `_build_events` 落事件前按绑定上下文剔除：`pe.responder_type == 员工 且 bound_set 非空 且 回复人 ∉ bound_set` → 跳过（不写事件行）。机器人与绑定员工回合照旧落事件；`bound_set` 为空（未绑定群）不剔除（维持现状）。

选事件层剔除而非聚合层过滤：事件行是 KPI/清单/时效/导出/分享页/月报重放的唯一数据源，在源头剔除使全部消费方零改动，且月报重放（逐日重解析绑定）与日报天然一致。

### D2 回合闭合：任一员工闭合，闭合动作按回复人分流

`reply_timeout_processor.py:88` 分类改为 `机器人 or 任一员工` 均触发 `state.on_valid_reply(roomid)`；`ignored_staff` 分支删除（`_resolve_responders` 保留，供闭合分流使用）。闭合后的记录处理按回复人分流：

- 回复人 ∈ 绑定并集 或 机器人 → `_mark_events_replied`（回填已回复，现状）；
- 回复人为非绑定员工 → 新增 `_remove_pending_events(roomid)`：删除该群全部 `pending_reply` 状态的 `ReplyTimeoutEvent`（物理删除逻辑行）。

消费汇总键 `ignored_staff`（processor :70、`chat_incremental_consumer.py:94-101`）移除，日志与测试同步。

### D3 "不提醒"的实现方式

替回先于阈值：回合闭合后自然不进扫描，无需额外逻辑。替回晚于阈值（已提醒、已落记录）：提醒消息无法撤回（接受，记入 Risks），记录由 D2 的移除动作清理；报告侧重跑后该回合整体消失（D1 剔除）。

### D4 存量口径翻新（实施时按用户口径细化：2026-08-01 起全部日报、skip-LLM、仅刷新配对/KPI/时效、零 LLM 费用）

- **指纹版本化**：`source_fingerprint` 掺入 `PAIRING_LOGIC_VERSION=2`（对齐分享页 `_RENDER_VERSION` 模式）——存量报告指纹自然失配，重跑通道（不带 `--clear`）即可强制按新口径重算，且幂等可断点续跑（已更新指纹的槽自动 skip）。
- **skip-llm 保留 LLM 栏目**：`process_slot` 在 skip_llm 时不再覆盖四个 LLM JSON 列（原地更新语义下旧值保留），并复用存量 `intent_classification_json.excluded_msgids`（消息排除口径与原报告一致）；`--clear` 硬删路径不使用（会丢 LLM 列）。
- 月报翻新：用户明确仅翻新日报；8-10 月月报仍为旧口径（`scripts/run_chat_analysis_monthly.py` 可零 LLM 费用重跑，待用户指令）。

## Risks / Trade-offs

- [已发出的提醒无法撤回，接收人可能看到"被提醒但记录页查无此条"] → 接受；可在提醒文案不变的前提下依赖记录页为准，若反馈强烈再评估在提醒文案加"以记录页为准"。
- [口径切换导致 KPI 超时数/未回复数/超时率下移，既有对账基线（如超时率基线）失效] → 重跑翻新 + 与业务重新确认新基线；切换日前后的报告数字不混合对比。
- [替回剔除依赖报告生成时点的绑定解析，与提醒时点的解析可能不同（中途改绑定）] → 与现行 `assigned_staff_id`/`responsibility_mode` 同等程度的时点依赖，接受；月报重放本就逐日重解析。
- [`_is_valid_reply` 注释与实现不符的历史文档 bug] → 本次改口径时一并修正 docstring。
- [「未匹配员工」轨变化：绑定群内替回不再落事件，该轨收窄为未绑定群回复] → coverage 语义仍自洽（各分类之和=事件总数），无需改聚合代码；测试断言更新。

## Migration Plan

无 DDL、无契约变更。上线顺序：部署代码（配对与闭合逻辑即时生效）→ 重跑近期报告翻新口径 → 与业务确认新对账基线。回滚 = 回滚代码 + 再次重跑受影响日期。
