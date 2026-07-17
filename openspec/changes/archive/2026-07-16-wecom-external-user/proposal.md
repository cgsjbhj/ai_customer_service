## Why

企微群聊采集链路（`scheduler/chat_sync`）已能按"天+群"维度持久化群聊消息，但落库消息里 `from_user` 只是一个原始 userid（如 `lutao`、`wm1_nqBgAA...`），下游无法知道"这个 userid 是谁、是什么身份"。

当前 `sender_type` 仅用 `"bot" | "user"` 二分（由 `_target_userid` 比对得出），粒度太粗：无法区分员工与客户，更无法把 userid 翻译成可读名称。下游（RAG 配对、运营查阅、问答抽取）每次消费都要重新拉群详情或人工对照，重复且低效。

本次变更新建**企微外部用户主数据表**，把"userid → 名称/类型/群/租户"的映射沉淀到数据源头，采集阶段一次性查表/补录，下游直接消费。同时配套一个运营维护页面，支持查询/编辑/删除。

## What Changes

### 后端 — 外部用户主数据表

- 新建 SQLAlchemy ORM 模型 `WecomExternalUser`（表 `wecom_external_users`），字段：
  - `wx_user_id`：企微用户 ID（`zhaohang` / `wm1_...` 等），建唯一索引
  - `user_type`：用户类型整数枚举（1=机器人，2=员工，3=客户，4=未知人员）
  - `group_name`：所在群名称
  - `name`：用户名称
  - `group_id`：租户 ID，默认 0（**语义=独立租户编号，与企微 roomid 解耦，采集时不自动填，由运营手动维护**）
  - `join_time`：加入时间（13 位毫秒时间戳，来自群详情 `join_time`，秒级转毫秒）
  - 继承 `Base` 获得主键、时间戳、`is_deleted` 逻辑删除字段
- 在 `app/models/__init__.py` 注册模型（否则 Alembic autogenerate 漏表）
- 生成 Alembic 迁移脚本并执行建表

### 后端 — 采集链路增强（发送者识别下沉）

- **修改 `scheduler/chat_sync/fetcher.py`** 的 `_group_by_date()`：对每条消息的 `from_user` 做批量查表 → 命中则把消息体的 `from` 替换为记录的用户名称、`sender_type` 设为记录的 `user_type` 整数；未命中则调 `WeworkAPI.get_group_detail(roomid)` 拉取群详情，**整群未入库成员批量 INSERT** 后回填本条消息。
- **`sender_type` 语义升级（BREAKING）**：从 `"bot" | "user"` 字符串改为整数 `1 | 2 | 3 | 4`（与用户类型枚举一致）。机器人(1) 由 `_target_userid` 命中判定，员工(2)/客户(3) 由群详情 member.type 映射（企微 type=1→员工，type=2→客户），无法判定→未知(4)。
- 消息体结构：保留 `from_user`（原始 userid），新增 `from`（用户名称）；`sender_type` 改为整数。
- 企微 member.type → 用户类型映射在采集入库时完成，机器人判定优先于 member.type。

### 后端 — 外部用户管理 API（全部 POST）

遵循项目"必须 POST"红线，新增端点：

- `POST /wecom-user/list`：分页查询，支持按 `user_type` 精确过滤、`name` 模糊搜索，可选 `group_name` 模糊、`group_id` 精确过滤
- `POST /wecom-user/update`：编辑单条，仅允许修改 `user_type`、`name`、`group_id`（`wx_user_id`/`group_name`/`join_time` 不可改）
- `POST /wecom-user/delete`：逻辑删除单条（`is_deleted=1`，走 `ActiveQuery` 自动过滤）

### 后端 — Repository / Service / Schema

- `app/repositories/wecom_user.py`：`WecomExternalUserRepository`，封装批量按 `wx_user_id` 查询、分页列表、整群批量 upsert、逻辑删除
- `app/services/wecom_user_service.py`：业务编排（列表/编辑/删除）
- `app/schemas/wecom_user.py`：Pydantic 契约（列表请求/响应、更新请求、删除请求）

### 前端 — 外部用户维护页面

- 新增 `src/api/modules/wecom-user.ts`：封装三个接口调用
- 新增 `src/views/wecom-users/WecomUserView.vue`：列表 + 搜索（用户类型下拉 + 用户名称模糊）+ 编辑弹窗 + 删除确认
- **路由**：`router/index.ts` 新增 `wecom-users` 路由，放在"会话挖掘"分组下（紧邻 `knowledge` 已入库知识之后）
- **菜单**：`DefaultLayout.vue` 的"会话挖掘"子菜单新增"外部用户"项

## Capabilities

### New Capabilities

- `wecom-external-user`：企微外部用户主数据能力
  - 维护群聊采集消息中 `from` userid 对应的用户信息（名称/类型/群/租户/加入时间）
  - 采集阶段批量查表 + 缺失时整群补录
  - 消息体 `from` 名称替换 + `sender_type` 整数标记
  - 运营页面查询/编辑/删除

### Modified Capabilities

- `chat-record-sync`：采集后落库的消息结构变更——`sender_type` 从 `"bot"|"user"` 字符串改为整数 `1|2|3|4`（**BREAKING**），新增 `from` 字段（用户名称），`from_user` 保留原始 userid。发送者身份判定从"仅 target_userid 二分"升级为"外部用户表主数据驱动 + 整群补录"。

## Impact

### 后端

- **新增**：`app/models/wecom_user.py`、`app/repositories/wecom_user.py`、`app/schemas/wecom_user.py`、`app/services/wecom_user_service.py`、`app/api/endpoints/wecom_user.py`
- **修改**：`app/models/__init__.py`（注册模型）、`app/api/router.py`（挂载新路由）、`scheduler/chat_sync/fetcher.py`（采集阶段查表+补录+消息体改写）
- **新增**：Alembic 迁移脚本（建 `wecom_external_users` 表 + `wx_user_id` 唯一索引）
- **不动**：`persister.py`（透传 `messages_json`，新字段自动随 JSON 写入）、`sync_task.py`（编排不变，依赖注入不变）

### 前端

- **新增**：`src/api/modules/wecom-user.ts`、`src/views/wecom-users/WecomUserView.vue`
- **修改**：`src/router/index.ts`（路由）、`src/layouts/DefaultLayout.vue`（菜单项）

### 测试

- 后端：`WecomExternalUserRepository` 单元测试（批量查询、整群 upsert、分页过滤）；采集链路单元测试（查表命中/未命中、整群补录、企微 type 映射、机器人优先判定）；`/wecom-user` 端点集成测试（列表过滤、编辑、删除）
- 前端：`wecom-user.ts` API 模块 mock axios 拦截器测试

### 依赖与系统

- 无新增第三方依赖（复用现有 httpx/SQLAlchemy/Pydantic/Naive UI）
- 新增一张表 + 一个 Alembic 迁移
- `sender_type` 整数化属 **BREAKING**：已落库的 `chat_record_days.messages_json` 历史消息仍是旧字符串 `"bot"|"user"`，下游消费需兼容新旧两种取值（兼容逻辑属下游职责，不在本次采集层范围；本次只保证新采集的消息落整数）

### 代码隔离红线

- 后端改动严格限于 `/backend`，前端改动严格限于 `/frontend`，互不跨界
