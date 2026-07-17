# wecom-external-user Specification

## Purpose
维护企微群聊采集消息中 `from` userid 对应的外部用户主数据（名称/类型/群/租户/加入时间），采集阶段批量查表 + 缺失时整群补录，并配套运营维护页面支持查询/编辑/删除。

## Requirements
### Requirement: 企微外部用户主数据表

系统 SHALL 提供企微外部用户主数据表 `wecom_external_users`，存储群聊采集消息中 `from` userid 对应的用户信息。表字段 MUST 包含：

- `wx_user_id`：企微用户 ID（字符串，业务唯一键，建唯一索引）
- `user_type`：用户类型整数枚举（1=机器人，2=员工，3=客户，4=未知人员）
- `group_name`：所在群名称（字符串）
- `name`：用户名称（字符串）
- `group_id`：租户 ID，整数，默认 0（语义=独立租户编号，与企微 roomid 解耦，采集时不自动填，由运营手动维护）
- `join_time`：加入时间（13 位毫秒时间戳，来自群详情 `join_time` 秒级时间戳 × 1000）
- 继承 `Base` 获得主键 `id`、`created_at`、`updated_at`、`is_deleted` 逻辑删除字段

模型 MUST 在 `app/models/__init__.py` 注册，否则 Alembic autogenerate 会漏表。

#### Scenario: 建表迁移生成且执行

- **WHEN** 运行 Alembic autogenerate
- **THEN** 生成包含 `wecom_external_users` 表的迁移脚本，含 `wx_user_id` 唯一索引
- **AND** 迁移执行后表存在且字段齐全

#### Scenario: 逻辑删除字段继承

- **WHEN** 查询 `wecom_external_users` 表
- **THEN** 每行含 `is_deleted`（0=未删，1=已删）、`created_at`、`updated_at`、`id` 字段
- **AND** 通过 `ActiveQuery` 的查询自动过滤 `is_deleted=1` 的记录

### Requirement: 采集阶段批量查表与消息体改写

`scheduler/chat_sync` 采集链路 SHALL 在 `ChatFetcher._group_by_date` 对消息分组前，对本批次所有消息的 `from_user` 集合做批量查表（`WHERE wx_user_id IN (...)`），产出 `wx_user_id → (name, user_type)` 映射。对每条消息：

- 命中映射 → 消息体新增 `from` 字段值为记录的 `name`，`sender_type` 设为记录的 `user_type` 整数
- 未命中 → 触发整群补录（见"整群成员批量补录"requirement），补录后回填本条消息
- `from_user` 原始 userid MUST 保留在消息体中（不覆盖）

机器人判定优先于查表映射：`from_user == _target_userid` 时，无论映射表是否有记录，`sender_type` MUST 设为 1（机器人），`from` 设为机器人账号名称（若表中有记录用记录名称，否则用 `_target_userid` 原值）。

#### Scenario: 命中表记录时 from 替换为名称并标记 user_type

- **WHEN** 一条消息 `from_user == "lutao"`，且 `wecom_external_users` 表中存在 `wx_user_id="lutao"`、`name="陆涛"`、`user_type=2` 的记录
- **THEN** 落库消息体含 `from="陆涛"`、`from_user="lutao"`、`sender_type=2`

#### Scenario: 机器人账号优先判定为 1 即使表里 user_type 不是 1

- **WHEN** 一条消息 `from_user == "jiedanzhuli6"`（等于 `_target_userid`），且表中该 userid 记录 `user_type=2`（员工）
- **THEN** 落库消息体 `sender_type` MUST 为 1（机器人），`from` 为记录的 `name`（若有记录）或 `"jiedanzhuli6"`（若无记录）

#### Scenario: from_user 保留原始 userid

- **WHEN** 采集改写消息体后落库
- **THEN** 消息体的 `from_user` 字段 MUST 保持原始 userid 不变，`from` 字段为用户名称（未命中且补录失败时保留 userid 原值）

### Requirement: 整群成员批量补录

当本批次存在表里查不到的 `from_user` 时，系统 SHALL 按其所在 `roomid` 调用 `WeworkAPI.get_group_detail(roomid, need_name=1)` 拉取群详情，对 `member_list` 做**以 `wx_user_id`（userid）判断存在性**的去重：批量查表中已存在的 `wx_user_id`，**已存在的记录跳过、不更新任何字段**（不覆盖 name/user_type/group_id），**仅对不存在的成员 INSERT** 到 `wecom_external_users`。同一 `roomid` 在本批次内只拉一次群详情。

INSERT 字段映射：

- `wx_user_id` = member.userid
- `name` = member.name
- `group_name` = 群详情.name
- `join_time` = member.join_time × 1000（秒级转毫秒）
- `group_id` = 0（采集不填，运营手动维护）

user_type 映射（机器人优先，覆盖 member.type）：

- `userid == _target_userid`（`WEWORK_TARGET_USERID`，默认 `jiedanzhuli6`） → user_type = 1（机器人）
- member.type == 1（员工） → user_type = 2（员工）
- member.type == 2（客户） → user_type = 3（客户）
- 其他/缺失 → user_type = 4（未知）

此映射规则是 user_type 的**单一真相源**：整群入库 INSERT 与消息体 `sender_type` 标记两处写入点都执行同一规则，不在读取侧做二次覆盖。

若 `from_user` 不在 `get_group_detail` 返回的 `member_list` 中（如用户已退群），系统 SHALL 兜底插入一条 `user_type=4`（未知）、`name=wx_user_id`（用 userid 占位）的记录（若该 userid 已存在则不插入、沿用现有记录），且本条消息的 `from` 保留原始 userid 不替换。补录失败（API 异常）不得中断整个采集任务。

#### Scenario: 整群未入库成员批量插入

- **WHEN** 本批次有未命中的 `from_user="lutao"` 属于 roomid=`wr1_xxx`，调 `get_group_detail("wr1_xxx")` 返回 30 个成员
- **THEN** 这 30 个成员中所有 `wx_user_id` 不在表里的成员全部 INSERT，已存在的成员跳过不更新
- **AND** 本批次内同一 roomid 不再重复调 `get_group_detail`
- **AND** 本条消息 `from` 回填为 `lutao` 对应成员的 `name`

#### Scenario: 企微 member.type 映射为用户类型

- **WHEN** 群详情某成员 `type=1`（员工）且 `userid != _target_userid`
- **THEN** 入库记录 `user_type=2`（员工）
- **WHEN** 群详情某成员 `type=2`（客户）
- **THEN** 入库记录 `user_type=3`（客户）

#### Scenario: 机器人账号入库为 1 优先于 member.type

- **WHEN** 群详情某成员 `userid="jiedanzhuli6"`（等于 `_target_userid`）且 `member.type=1`
- **THEN** 入库记录 `user_type=1`（机器人），不被 member.type=1 带偏成员工(2)

#### Scenario: 已存在的 userid 不被更新

- **WHEN** 群详情 `member_list` 含 `userid="lutao"`，但表中已存在 `wx_user_id="lutao"` 的记录（如运营已手改 user_type/group_id）
- **THEN** 该记录不被整群入库更新（name/user_type/group_id 等字段保持原值）
- **AND** 仅不存在的成员被 INSERT

#### Scenario: from 用户不在 member_list 时兜底未知

- **WHEN** 未命中的 `from_user="gone_user"` 所属 roomid 的群详情 `member_list` 中找不到该 userid
- **THEN** 插入一条 `wx_user_id="gone_user"`、`user_type=4`、`name="gone_user"` 的记录（若已存在则沿用现有记录）
- **AND** 本条消息 `from` 保留 `"gone_user"` 不替换

#### Scenario: 补录 API 异常不中断采集

- **WHEN** `get_group_detail(roomid)` 抛异常
- **THEN** 该 roomid 的未命中 from 跳过补录（`from` 保留 userid、`sender_type` 设为 4）
- **AND** 采集任务继续处理其他消息，不整体中断

### Requirement: 外部用户列表查询接口

系统 SHALL 提供 `POST /wecom-user/list` 接口，分页查询外部用户。请求参数 MUST 支持：

- `page`（页码，从 1 开始）、`page_size`（每页条数，受 `MAX_PAGE_SIZE` 约束）
- `user_type`（可选，整数枚举精确过滤）
- `name`（可选，用户名称模糊搜索，`ILIKE %name%`）
- `group_name`（可选，群名称模糊搜索）
- `group_id`（可选，租户 ID 精确过滤）

响应 MUST 为 `PageResponse`，含 `data`（当前页 `WecomUserItem` 列表）和 `meta`（page/page_size/total）。查询 MUST 通过 `ActiveQuery` 自动过滤 `is_deleted=1`。响应遵循统一 `{code, msg, data, meta}` 契约，需登录（`get_current_user`）。

`WecomUserItem` 字段：`id`、`wx_user_id`、`user_type`、`group_name`、`name`、`group_id`、`join_time`、`created_at`、`updated_at`。

#### Scenario: 按用户类型过滤

- **WHEN** POST `/wecom-user/list` 请求体 `{user_type: 3, page: 1, page_size: 20}`
- **THEN** 响应 `data` 只含 `user_type=3`（客户）的记录，`meta.total` 为客户总数

#### Scenario: 用户名称模糊搜索

- **WHEN** POST `/wecom-user/list` 请求体 `{name: "陆", page: 1, page_size: 20}`
- **THEN** 响应 `data` 含所有 `name` 包含"陆"的记录（如"陆涛"、"陆羽"）

#### Scenario: 分页返回正确

- **WHEN** 表中有 50 条记录，请求 `{page: 2, page_size: 20}`
- **THEN** 响应 `data` 含第 21-40 条，`meta` 为 `{page: 2, page_size: 20, total: 50}`

#### Scenario: 逻辑删除记录被过滤

- **WHEN** 某记录 `is_deleted=1`，请求列表
- **THEN** 该记录不出现在响应 `data` 中，也不计入 `total`

### Requirement: 外部用户编辑接口

系统 SHALL 提供 `POST /wecom-user/update` 接口，编辑单条外部用户。请求参数 MUST 含 `id`（主键）及可选字段 `user_type`、`name`、`group_id`。**仅允许修改这三个字段**；`wx_user_id`、`group_name`、`join_time` 不可改（接口不接受这些字段）。记录不存在时 MUST 抛 `AppException(code=NOT_FOUND)`。响应为更新后的 `WecomUserItem`，需登录。

#### Scenario: 编辑用户类型与租户 ID

- **WHEN** POST `/wecom-user/update` 请求体 `{id: 10, user_type: 2, group_id: 100}`
- **THEN** 记录 `id=10` 的 `user_type` 更新为 2、`group_id` 更新为 100，`updated_at` 刷新
- **AND** 响应 `data` 为更新后的完整记录

#### Scenario: 编辑不存在的记录

- **WHEN** POST `/wecom-user/update` 请求体 `{id: 99999, user_type: 2}`，该 id 不存在或已删除
- **THEN** 响应 `code` 为 `NOT_FOUND`（1004），HTTP 404，`msg` 提示用户不存在

#### Scenario: 不可改字段被忽略

- **WHEN** 请求体含 `wx_user_id`、`group_name`、`join_time` 字段
- **THEN** 这些字段不被更新（schema 层不接收或忽略），仅 `user_type`/`name`/`group_id` 生效

### Requirement: 外部用户删除接口

系统 SHALL 提供 `POST /wecom-user/delete` 接口，逻辑删除单条外部用户（设置 `is_deleted=1`，不物理删除）。请求参数 MUST 含 `id`。记录不存在时 MUST 抛 `AppException(code=NOT_FOUND)`。删除后该记录不再出现在列表查询中（`ActiveQuery` 自动过滤）。响应为空 `data` + 成功 `msg`，需登录。

#### Scenario: 逻辑删除成功

- **WHEN** POST `/wecom-user/delete` 请求体 `{id: 10}`，记录存在
- **THEN** 记录 `id=10` 的 `is_deleted` 置为 1
- **AND** 响应 `code=0`，`msg="删除成功"`
- **AND** 后续列表查询不含该记录

#### Scenario: 删除不存在的记录

- **WHEN** POST `/wecom-user/delete` 请求体 `{id: 99999}`，该 id 不存在或已删除
- **THEN** 响应 `code` 为 `NOT_FOUND`（1004），HTTP 404

### Requirement: 前端外部用户维护页面

前端 SHALL 新增外部用户维护页面 `WecomUserView.vue`，提供查询、编辑、删除功能。页面 MUST 放在"会话挖掘"菜单组下（侧边栏"会话挖掘"子菜单新增"外部用户"项，路由 `wecom-users`，紧邻"已入库知识"之后）。

页面功能 MUST 包含：

- 搜索区：用户类型下拉（1机器人/2员工/3客户/4未知，可清空）+ 用户名称模糊输入框 + 搜索按钮
- 列表表格：展示 id、wx_user_id、用户类型（Tag 渲染）、名称、群名称、租户 ID、加入时间、操作列
- 操作列：编辑按钮（弹窗）、删除按钮（NPopconfirm 确认）
- 编辑弹窗：仅可改用户类型、用户名称、租户 ID
- 分页：传统 page/page_size 分页（支持跳页）
- 调用 `src/api/modules/wecom-user.ts` 封装的三个接口，走统一 Axios 实例

#### Scenario: 页面挂载在会话挖掘菜单组

- **WHEN** 用户登录后展开侧边栏"会话挖掘"菜单
- **THEN** 子菜单含"外部用户"项，点击后路由跳转到 `/wecom-users`，渲染 `WecomUserView.vue`

#### Scenario: 搜索过滤生效

- **WHEN** 用户在搜索区选用户类型=客户、输入名称"陆"后点搜索
- **THEN** 表格只展示 `user_type=3` 且名称含"陆"的记录

#### Scenario: 编辑弹窗仅允许改三个字段

- **WHEN** 用户点某行"编辑"按钮，弹窗打开
- **THEN** 弹窗表单只含用户类型、用户名称、租户 ID 三个可编辑字段，`wx_user_id`/`group_name` 只读或不可见

#### Scenario: 删除带确认

- **WHEN** 用户点某行"删除"按钮
- **THEN** 弹出 NPopconfirm 确认框，确认后调删除接口，成功后刷新列表
