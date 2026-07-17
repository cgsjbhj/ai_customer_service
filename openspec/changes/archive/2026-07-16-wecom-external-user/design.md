## Context

企微群聊采集链路 `scheduler/chat_sync/` 已落地以下模块（见 `mark-bot-sender-in-chat-sync` 变更与现有代码）：

- `decryptor.py` — `MessageDecryptor._format()` 把解密消息格式化为 `{msgid, from_user, msgtype, content, sdkfileid, msgtime}`。
- `fetcher.py` — `ChatFetcher` 编排拉取/解密/群验证/按日期分组；`_group_by_date()` 已在 `formatted` 上补充 `room_name` 与 `sender_type`（当前 `"bot"|"user"`）。
- `persister.py` — 按 (collect_date, roomid) upsert 到 `chat_record_days.messages_json`（JSON 数组透传）。
- `wework_api.py` — `WeworkAPI.get_group_detail(chat_id)` 返回群详情（含 `member_list`，每项 `{userid, type, join_time, name, ...}`，见 `tmp.json`）。

现有 `sender_type` 仅用 `_target_userid` 二分（bot/user），粒度太粗；`from_user` 只是原始 userid，下游无法知道"是谁、什么身份"。

本次变更引入**外部用户主数据表** `wecom_external_users`，把 userid→名称/类型/群/租户的映射沉淀到源头，采集阶段批量查表 + 缺失时整群补录，下游直接消费。

项目红线约束：

- 后端 POST-only、统一 `{code,msg,data}` 响应、`AppException` 不抛 `HTTPException`、`ActiveQuery` 自动过滤逻辑删除、模型必须在 `app/models/__init__.py` 注册。
- 不写兼容性代码（CLAUDE.md 规则 3）——但 `sender_type` 整数化属 BREAKING，历史 `messages_json` 仍是旧字符串，**读取侧兼容属下游职责**，本次采集层只保证新消息落整数（这一点在 spec 的 Non-Goals 里明确）。
- 修改后端必须跑 `cd backend && .venv/bin/python3 -m pytest`；修改前端必须跑 `npx vitest run`。
- 前后端代码隔离：后端改动限于 `/backend`，前端改动限于 `/frontend`。

用户已拍板的三项关键决策（propose 阶段 AskUserQuestion 确认）：

1. `sender_type` **替换为整数 1/2/3/4**（机器人/员工/客户/未知），废弃 `"bot"|"user"` 字符串；消息体保留 `from_user` 原始 userid，新增 `from` 存用户名称。
2. from 用户表里不存在时，拉 `get_group_detail` 后**整群未入库成员批量 INSERT**。
3. `group_id` 语义=**独立租户编号**，与企微 roomid 解耦，采集时不自动填（默认 0），由运营在前端手动维护。

## Goals / Non-Goals

**Goals:**

- 新建 `wecom_external_users` 主数据表，字段覆盖需求（wx_user_id/user_type/group_name/name/group_id/join_time）。
- 采集阶段对每条消息 `from_user` 做批量查表：命中则替换 `from` 为名称 + `sender_type` 设为记录的 user_type 整数；未命中则拉群详情、整群批量入库后回填本条消息。
- `sender_type` 语义升级为整数 1/2/3/4，企微 member.type 映射（1→员工，2→客户），机器人(1) 优先由 `_target_userid` 判定。
- 提供运营维护页面（查询/编辑/删除），放在"会话挖掘"菜单组下。
- 全部新增端点 POST-only、统一响应、逻辑删除。

**Non-Goals:**

- 不处理历史已落库 `messages_json` 的 `sender_type` 回填（旧字符串 `"bot"|"user"` 不迁移；读取侧兼容由下游消费方负责）。
- 不改 `chat_record_days` 表结构（`from`/`sender_type` 仍在消息级 JSON，透传落库）。
- 不改 `persister.py`、`sync_task.py` 的编排（persister 透传 JSON，sync_task 依赖注入不变）。
- 不自动维护 `group_id`（采集不填，运营手动编辑）；不为 `group_id` 做租户体系建模。
- 不做外部用户的"跨群聚合"（同一 userid 出现在多个群，当前以"最近一次入库的群信息"为准，不做多群关联表）。
- 不新增企微 API 客户端（复用 `WeworkAPI.get_group_detail`）。
- 不改前端既有页面，仅新增页面 + 路由 + 菜单项。

## Decisions

### 决策 1：外部用户表唯一键 = `wx_user_id`，不做"用户×群"多对多

`wecom_external_users` 以 `wx_user_id` 为业务唯一键（建唯一索引），一行一用户。同一 userid 出现在多个群时，`group_name` 字段记录"最近一次入库/补录时的群名称"，被新群覆盖。

**理由**：需求只要求"from userid 对应的信息"，没有跨群关联诉求；多对多会引入关联表，过度设计。运营维护的是"这个 userid 是谁"，群名称只是辅助信息。

**备选**：`wecom_external_users` + `wecom_user_group_assoc` 关联表（userid×roomid 多对多）——被否，超出需求范围，且查询/编辑复杂度上升。

**取舍**：同一用户在多个群的 `group_name` 会被后入库的群覆盖。这是可接受的损失——运营主要看 `name`/`user_type`，群名称非关键；若后续有诉求再加关联表。

### 决策 2：`sender_type` 整数化（BREAKING），企微 member.type 映射在采集入库时完成

`sender_type` 取值改为整数：1=机器人、2=员工、3=客户、4=未知。映射规则：

| 来源 | user_type |
|------|-----------|
| `userid == _target_userid` | 1（机器人，优先判定，覆盖 member.type） |
| 群详情 member.type == 1（员工） | 2（员工） |
| 群详情 member.type == 2（客户） | 3（客户） |
| member 中找不到 / type 缺失 / 其他 | 4（未知） |

**机器人优先**：先判 `userid == _target_userid`，命中直接 user_type=1，不再看 member.type（机器人账号在 member.type 里也是 1，会被误判为员工）。

**两条写入点都执行此映射（单一真相源）**：(1) 整群补录入库时 INSERT 的 `user_type`；(2) 消息体 `sender_type` 标记。映射规则只在写入时生效，不在读取侧做二次覆盖——保证表数据与派生数据一致。

**整群入库去重边界**：以 `wx_user_id`（userid）批量查表判断存在性，**已存在的记录跳过、不更新任何字段**（不覆盖 name/user_type/group_id，避免运营手改或正确判定被回写覆盖），**不存在的才 INSERT** 并应用上述映射。这意味着已存在记录的 user_type 不会被"顺便修正"——但新表首次采集即按正确映射入库，不存在历史错误数据，因此无需修正。

**理由**：整数枚举与表的 `user_type` 字段完全对齐，下游无需做字符串↔整数转换；4 类区分支撑 RAG 配对（客户提问 vs 员工/机器人回答）。机器人优先避免机器人账号被 member.type=1 带偏成员工。

**备选**：保留 `"bot"|"user"` 字符串 + 新增 `sender_user_type` 整数并存——被否，两个字段语义重叠，易不一致；用户已选"替换为整数"。

**BREAKING 影响**：历史 `messages_json` 的 `sender_type` 是 `"bot"|"user"`，新采集是 `1|2|3|4`。下游消费需兼容两种取值。采集层不写兼容代码（CLAUDE.md 规则 3），兼容由下游负责。

### 决策 3：from 用户表不存在时，整群批量入库

采集时收集本批次所有消息的 `from_user` 集合，批量查表（`WHERE wx_user_id IN (...)`）。未命中的 userid，按其所在 `roomid` 调 `get_group_detail(roomid)` 拉群详情，把 `member_list` 中**所有未入库成员**一次性 INSERT（含 name/type/join_time/group_name），然后从入库结果回填本条消息的 `from`/`sender_type`。

**roomid 级去重**：同一 roomid 多条消息的多个未命中 from，只拉一次 `get_group_detail`（该 roomid 的群详情缓存复用，复用 `_ensure_known_rooms` 已有的 roomid 处理时机或在 `_group_by_date` 前新增一轮补录）。

**理由**：整群入库一次 API 调用补齐所有成员，避免"每条消息拉一次群详情"的 N 倍 API 调用（企微限频）。用户已选此方案。

**备选**：仅补当前 from 用户——被否，API 调用结果仅用一次，下次同群其他 from 又要拉，浪费且易触限频。

**兜底**：若 `from_user` 不在 `get_group_detail` 返回的 `member_list` 中（极端情况，如用户已退群），则插一条 `user_type=4`（未知）、`name=wx_user_id`（用 userid 占位）的记录，`from` 保留原始 userid 不替换（避免下游看到空名称）。

### 决策 4：`group_id` 采集不填，运营手动维护

`group_id` 默认 0，采集入库时不自动赋值（不写 roomid 进去）。运营在前端编辑页面手动修改 `group_id`。

**理由**：用户明确 `group_id` = 独立租户编号，与企微 roomid 解耦。采集层不知道业务租户映射，强行填 roomid 会污染语义。

**备选**：采集时填 roomid——被否，与"独立租户编号"语义冲突。

### 决策 5：采集补录逻辑放在 `fetcher.py`，新增 repository 依赖

在 `ChatFetcher` 构造函数注入 `WecomExternalUserRepository`（或直接传 `AsyncSession`，在 fetcher 内部构造 repo）。`_group_by_date` 调用前新增一轮"批量查表 + 未命中整群补录"，产出 `wx_user_id → (name, user_type)` 映射，供 `_group_by_date` 改写消息体。

**`sender_type` 改写位置**：替换 `_group_by_date` 中现有的 `formatted["sender_type"] = "bot" if ... else "user"` 行（fetcher.py:265），改为查映射表 + 机器人优先判定。

**理由**：fetcher 已持有 `_api`（`WeworkAPI`）和 `_target_userid`，补录逻辑天然归属此处；persister 不变（透传 JSON）。

**session 来源**：`sync_task.py` 已创建 `AsyncSessionLocal()` 并传给 `ChatPersister`，同一 session 复用给 fetcher 的用户 repo（同一事务，补录 + 消息落库一致）。

### 决策 6：前端页面用传统分页（page+page_size），不用游标分页

knowledge 页面用游标分页，但外部用户表数据量可控（群成员级别，非消息级别），用传统 `page/page_size + total` 分页更直观，支持"跳页"。复用 `PageResponse` 包装。

**理由**：外部用户是运营维护型列表，需要"共 N 条、第 X 页"的明确分页，游标分页不支持跳页，不适合维护场景。

### 决策 7：编辑仅允许改 `user_type`/`name`/`group_id`

`wx_user_id`（业务唯一键）、`group_name`（采集维护）、`join_time`（采集维护）不可改。编辑接口只接受这三个字段。

**理由**：`wx_user_id` 是身份标识不能改；`group_name`/`join_time` 由采集链路维护，人工改了会被下次采集覆盖，无意义。运营真正需要纠正的是"用户类型判定错误"和"租户归属"。

## Risks / Trade-offs

- **[BREAKING: sender_type 类型变更]** → 历史消息 `messages_json` 仍是 `"bot"|"user"` 字符串，下游消费需兼容 `int|str` 两种取值。**缓解**：在 spec Non-Goals 明确读取侧兼容属下游职责；本次只保证新消息落整数。下游若已依赖 `sender_type`，需在消费时做 `isinstance` 判断。
- **[整群补录的 API 调用放大]** → 一个新群首次出现时，无论本批次有多少未命中 from，只拉一次 `get_group_detail`；但若同一 roomid 在不同批次反复出现新 from（理论上补录一次后该群成员全入库，不会反复），需确认补录覆盖整群。**缓解**：补录时对 `member_list` 全员做"未入库才 INSERT"，一次补齐；后续同群 from 全部命中查表，不再调 API。
- **[机器人账号在 member.type 也是 1]** → 若不优先判定 `_target_userid`，机器人会被误判为员工(2)。**缓解**：决策 2 明确机器人判定优先于 member.type 映射。
- **[get_group_detail 失败/退群用户不在 member_list]** → from 拉不到详情。**缓解**：决策 3 兜底插 `user_type=4` 占位记录，`from` 保留原始 userid，不抛异常中断采集（采集任务已有 try/except 包裹，单条失败不影响整体）。
- **[同一 userid 多群，group_name 被覆盖]** → 决策 1 的取舍，可接受。
- **[group_id 运营手填，初始全 0]** → 短期内按 group_id 过滤无意义。**缓解**：这是预期行为，运营逐步维护；列表查询 group_id 过滤为可选条件。
- **[join_time 秒→毫秒转换]** → `tmp.json` 的 `join_time` 是 10 位秒级时间戳，表字段统一 13 位毫秒（与 Knowledge.upload_time 对齐）。**缓解**：入库时 `join_time * 1000`。
- **[测试覆盖]** → 新增表 + 采集改写 + 端点，需补单元/集成测试，覆盖率阈值 40%（CLAUDE.local.md）。**缓解**：tasks 里明确测试清单。

## Migration Plan

1. **后端先行**：新增模型 → 注册 → 生成并执行 Alembic 迁移建表 → 写 repository/service/schema/endpoint → 改 fetcher 采集补录 → 跑 `pytest`。
2. **前端跟进**：新增 API 模块 → 新增页面 → 路由 + 菜单 → 跑 `vitest`。
3. **部署**：先后端（迁移建表 + 新采集逻辑上线），再前端（页面可用）。
4. **回滚**：若采集补录逻辑出问题，回滚 fetcher 改动即可（表与端点独立，不影响既有采集）；表可保留（无副作用）。迁移为纯新增表，回滚仅需 `alembic downgrade -1`。
5. **历史数据**：不回填历史 `messages_json` 的 `sender_type`，新采集自然落整数，历史数据自然淘汰。

## Open Questions

无（propose 阶段三项关键决策已通过 AskUserQuestion 确认：sender_type 整数化、整群批量入库、group_id 独立租户编号）。实现期若发现企微 member.type 有 1/2 以外的取值，按决策 2 兜底为 4（未知）。
