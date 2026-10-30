# Design

## Context

- 对标微盛「回复超时记录」（SS 工具）：规则集（成员×阈值×群名关键词×生效时段×通知对象）、结束语白名单、超时记录页（触发人/回复状态）。
- v1 已上线（全局阈值 + 绑定路由 + 同回合一次 + 按人聚合），开关已因绑定漂移事故关闭；binding-auto-sync 将解决绑定跟手。
- 我们的优势：曼云存档号全量群可见，"某人的群" = 绑定系统（SS 需按账号购买存档）；代号规则（binding-auto-sync）保证绑定与群名同步。

## Goals / Non-Goals

- **Goals**：规则集引擎（人×档位×筛选×时段）；按人提醒语义（回合×人一次）；结束语白名单；超时事件落库 + 记录页；控制中心规则/白名单维护。
- **Non-Goals**：内部群 webhook 机器人推送；"无法回复"人工状态（v3）；历史回溯；跨回合升级提醒（v1 已含同回合一次）。

## Decisions

### D1 规则模型与解析

- 存储：`reply_timeout.rules`（system_configs JSON 数组）与 `reply_timeout.whitelist`（关键词数组）；`reply_timeout.enabled/threshold_seconds` 沿用（全局开关与默认档）。
- 元素：`{name, staff_wx_ids[], threshold_seconds, room_keyword?, schedule?{weekdays[], start, end}, notify_wx_ids?[]}`（缺省通知=staff 本人）。
- 解析（`ReplyTimeoutRuleResolver.resolve(roomid, room_name, bound_staff, now) -> {wx: (threshold, rule_name, notify_to)}`）：人 ∈ 集合 ∧ （无关键词 或 群名含关键词）∧ （无时段 或 当前在时段内）→ 取最小阈值；无人命中 → 全员默认档。全局开关仍是总闸。
- 校验：staff/notify 全在职、阈值 60-3600、时段格式合法；非法整体 400。

### D2 状态机 v2：按人提醒

- turn hash 新增按人已提醒字段 `ru:{wx}=1`；`reminded` 旧字段废弃兼容（首版升级忽略）。
- `reply_timeout_scan.lua` v2：入参 `min_threshold_ms`（Python 侧由规则集算出全体最小档）与 `now`；取 score ≤ now-min_threshold 且 **未"全员提醒完"**（无 `rall` 标记）的回合，返回 roomid/first_at/excerpt/room_name + 已提醒 wx 列表（HGETALL ru:*）。
- Python（remind 层）：对每回合解析每人档位 → 到点且 `ru:{wx}` 未置者提醒 → HSET ru:{wx}（单命令原子，不必 Lua）；当全体绑定人均已置 → HSET rall 1（扫描不再返回）。
- 回合闭合照旧（有效回复 → DEL turn + ZREM；事件层回填已回复）。

### D3 白名单

- `reply_timeout_processor` 开回合前判：内容 strip 后「完全匹配」精确比对 / 「包含」子串比对，预置词库常量（好的/嗯/OK/可以/收到/谢谢 等，与报告收尾话术对齐）+ 自定义。仅拦截**开回合**（回合内后续消息不判定，保持简单）。

### D4 事件落库与记录页

- 新表 `reply_timeout_events`（alembic）：roomid、room_name、first_msgid、first_at、excerpt、staff_wx_id、staff_name、rule_name、threshold_seconds、reminded_at、status（pending_reply/replied）、replied_at；索引（staff_wx_id, reminded_at）/(status)。
- 写入时机：按人提醒成功后 insert；回合闭合时该 roomid+first_msgid 的 pending 事件回填 replied+时间（消费侧 close 路径顺带 UPDATE）。
- 接口：POST `/reply-timeout/events`（筛选：群关键词/负责人/状态/起止时间 + 分页）。记录页前端新页 `views/timeout-records/`（系统中心组）。

### D5 扫描任务与配置接口

- scanner：每轮读 enabled+rules+whitelist → min_threshold → scan v2 → resolver 按人判档 → 聚合推送（按 notify_to 聚合，复用 build_remind_content，附规则名）→ 事件落库 → ru/rall 标记。
- 接口：POST `/system-configs/timeout-rules/get|save`（整体保存，含白名单）。
- ConsoleView：「超时提醒」卡片扩展为含规则列表（NDrawer 编辑：名称/员工多选/阈值/关键词/时段）+ 白名单标签编辑；沿用开关+默认阈值。

### D6 前端记录页

- 「超时记录」页：筛选栏（群关键词/负责人选择/状态 NSelect/日期范围）+ NDataTable（群/摘要/负责人/规则与阈值/提醒时间/状态 NTag 已回复-未回复/回复时间）+ 分页；动效 token 标准。

## Risks / Trade-offs

- **规则组合复杂度**（多人多规则交叉）：解析器纯函数 + 全量单测矩阵；提醒量以 ru 按人幂等兜底。
- **min_threshold 扫描窗口**：低档位规则使扫描更频繁命中同回合（未到其档位的人不提醒但回合反复返回）——ru 列表返回供 Python 判跳过，量级小（每分钟一轮，开放回合有限）。
- **事件表增长**：量级 = 提醒次数（低频），按月分区/清理 v3 再议。

## Migration Plan

- 新迁移：`reply_timeout_events` 表（纯新增）。Lua v2 脚本替换（evalsha 自动重载，无需迁移）。旧 `reminded` 字段自然过期（TTL 6h）。
- 上线序：依赖 binding-auto-sync 归档后实施；部署默认开关仍关。

## Open Questions

无（SS 语义已由文档+口述双确认；按人提醒语义为 SS "通知对应员工" 的直接对应）。
