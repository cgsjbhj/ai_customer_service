# chat-record-sync Specification

## Chat Record Sync Capability

### Requirement: C-SDK ctypes 封装

系统 SHALL 使用 ctypes 加载 `libWeWorkFinanceSdk_C.so`，封装以下 C 函数：`NewSdk`、`DestroySdk`、`Init`、`GetChatData`、`DecryptData`、`NewSlice`、`FreeSlice`、`GetMediaData`、`NewMediaData`、`FreeMediaData`。

#### Scenario: SDK 初始化成功

- **WHEN** `corpid` 和 `secret` 配置正确，`.so` 文件可加载
- **THEN** `Init` 返回 0，SDK 可正常调用

#### Scenario: SDK 初始化失败

- **WHEN** `corpid` 或 `secret` 无效
- **THEN** `Init` 返回非 0 错误码，任务记录 error 日志并终止本次采集

### Requirement: RSA 解密 encrypt_random_key

系统 SHALL 使用 RSA PKCS1 (2048-bit) 私钥解密 `GetChatData` 返回的 `encrypt_random_key`，得到 `encrypt_key` 后传入 `DecryptData`。

#### Scenario: RSA 解密成功

- **WHEN** 正确配置企业 RSA 私钥（PEM 格式）
- **THEN** Base64 decode `encrypt_random_key` → RSA PKCS1 decrypt → 得到 32 字节 `encrypt_key`，传入 `DecryptData` 成功解密消息

### Requirement: 拉取+解密逻辑独立成包

实时扫描 SHALL 将拉取与解密逻辑封装在 `scheduler/chat_sync/` 包内。FastAPI 业务层 MUST NOT 包含拉取与解密代码。

#### Scenario: 定时任务调用 chat_sync 入口

- **WHEN** Asyncz 调度器触发 cron 任务
- **THEN** 任务调用 `scheduler.chat_sync.sync_chat_records()` 执行采集流程

#### Scenario: FastAPI 层不含拉取逻辑

- **WHEN** 检索整个 `app/` 目录的代码
- **THEN** 不存在对企微 C-SDK 方法（`GetChatData`、`DecryptData`）的导入或调用

#### Scenario: macOS 开发环境优雅降级

- **WHEN** 在 macOS 上运行定时任务且 `.so` 文件不可加载
- **THEN** 任务记录 warning 日志"SDK 不可用，跳过拉取"并正常返回，不抛异常、不阻塞调度器

### Requirement: 每日定时采集前一天记录

系统 SHALL 每天在指定时间（默认凌晨 1 点）自动执行采集任务，采集目标为前一天 00:00:00~23:59:59 的群聊聊天记录。

#### Scenario: cron 触发完成前一天采集

- **WHEN** 系统时间为 2026-07-13 01:00:00
- **THEN** 调度器触发 `sync_chat_records`，任务采集 2026-07-12 00:00:00~23:59:59 的群聊记录

#### Scenario: 任务因资源竞争跳过一次调度

- **WHEN** 前一次采集尚未结束，新的调度触发
- **THEN** 由于 `max_instances=1`，新调度被 coalesce，不并发执行

### Requirement: 容错重试：采集缺失日期

系统 SHALL 在每次成功运行后，检查 `collection_tracker` 表确认 `(today - 5 days)` 到 `(today - 2 days)` 之间是否有未采集的日期，如有则在本轮运行中补拉。

#### Scenario: 补拉前一天缺失数据

- **WHEN** 7月3日的运行因故障未成功，7月4日运行成功采集了 7月3日 数据
- **THEN** 系统检查发现 7月2日 也未采集，继续从 archive 数据中过滤 7月2日 的消息并入库
- **AND** 7月2日 和 7月3日 都写入 `collection_tracker` 表

### Requirement: 从 archive 数据中动态发现群聊并验证成员身份

采集 SHALL 通过 C-SDK `GetChatData` 获取全量消息，从解密消息中提取 unique `roomid`（`roomid != ""`），然后调用外部群管理 API `POST /cgi-bin/externalcontact/groupchat/get` 获取群详情和成员列表，验证 `jiedanzhuli6` 是否在群中。

#### Scenario: 从消息中发现群聊并验证

- **WHEN** 系统解密一批消息，从中提取出 5 个 unique `roomid`
- **THEN** 对每个 roomid 调用 `groupchat/get` 获取 `member_list`
- **AND** 仅保留 `member_list` 中包含 `userid=jiedanzhuli6` 且 `type=1` 的群聊
- **AND** 未被验证通过的群聊消息被丢弃

### Requirement: 存储按天+群 id 维度

聊天记录 SHALL 以 `(collect_date, roomid)` 为唯一维度存储于 `chat_record_days` 表，一天一群一行，当日该群全部消息以 JSON 数组存于单字段。

#### Scenario: 同天同群消息聚合到同一行

- **WHEN** 某群 roomid="roomA" 在 2026-07-12 有 10 条消息
- **THEN** `chat_record_days` 表中存在一行 `(collect_date="2026-07-12", roomid="roomA")`，其 `messages_json` 包含 10 条消息记录

#### Scenario: 按天+群查询命中单行

- **WHEN** 前端请求 `collect_date="2026-07-12"` + `roomid="roomA"` 的消息
- **THEN** 查询直接命中上述行，返回 `messages_json` 中的消息数组

### Requirement: 消息类型过滤

系统 SHALL 只保留类型为 `text` 和 `image` 的消息，其他类型（`emotion`、`voice`、`video`、`file`、`link` 等）MUST 丢弃，不入库。

#### Scenario: 表情消息被过滤

- **WHEN** 解密后的消息 `msgtype` 为 `emotion` 或 `sticker`
- **THEN** 该消息不被写入 `messages_json`

#### Scenario: 文本和图片被保留

- **WHEN** 解密后的消息 `msgtype` 为 `text` 或 `image`
- **THEN** 该消息被写入 `messages_json`（`text` 存 `content` 字段，`image` 存 `sdkfileid`，用于后续通过 `GetMediaData` 下载图片）

## Chat Record View Capability

### Requirement: 后端查询接口只读

FastAPI 端点 SHALL 仅提供只读查询功能，MUST NOT 触发任何拉取或解密操作。

#### Scenario: 查询接口不触发采集

- **WHEN** 客户端调用 `POST /chat-records/messages`
- **THEN** 接口仅从 DB 读取数据返回，不调用 C-SDK 或任何网络请求

#### Scenario: 按天筛选

- **WHEN** 客户端携带 `{"collect_date": "2026-07-12"}` 调用 `POST /chat-records/groups`
- **THEN** 返回 2026-07-12 当日有消息记录的所有群聊列表

#### Scenario: 按天+群联合筛选

- **WHEN** 客户端携带 `{"collect_date": "2026-07-12", "roomid": "roomA"}` 调用 `POST /chat-records/messages`
- **THEN** 返回该日该群的完整消息列表

### Requirement: 数据独立建表与迁移

聊天记录 SHALL 存储于独立新建表 `chat_record_days`。新表 MUST 继承 `BaseModelMixin` 获得逻辑删除字段，MUST 在 `app/models/__init__.py` 注册，MUST 通过 Alembic 迁移创建。

#### Scenario: autogenerate 发现新表

- **WHEN** 执行 `alembic revision --autogenerate -m "add chat_record_days"`
- **THEN** 生成的迁移脚本包含 `CREATE TABLE chat_record_days` 语句

### Requirement: 前端展示页面

前端 SHALL 提供独立的聊天记录展示页面，支持按天（日期选择器）和按群（下拉选择器）筛选，文本消息直接渲染、图片消息用 `NImage` 组件展示缩略图并支持预览。

#### Scenario: 选择日期与群聊后展示对应消息

- **WHEN** 用户在页面选择 2026-07-12 和群聊 roomA
- **THEN** 页面显示该日该群的所有消息（文本显示文字内容，图片显示缩略图，可点击预览大图）

### Requirement: 前端路由与菜单接入

聊天记录页面 SHALL 在 `src/router/index.ts` 注册为懒加载路由，并在 `DefaultLayout.vue` 的侧边栏菜单中展示，归入"会话挖掘"分组。

#### Scenario: 登录后从侧边栏进入聊天记录页

- **WHEN** 用户登录系统，展开侧边栏的"会话挖掘"分组
- **THEN** 可以看到菜单项"群聊记录"，点击后路由到 `/chat-records`，页面正常渲染
