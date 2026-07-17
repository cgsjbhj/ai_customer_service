## Context

`GMCustomerService` 是一个 AI 客服系统，后端为 FastAPI + SQLAlchemy async + LangGraph，前端为 Vue 3 + Naive UI，采用 openspec spec 驱动开发。

用户需要接入**企微（企业微信）会话内容存档**能力，定时拉取指定用户所在所有群聊的前一天聊天记录，解密后持久化存储，并提供后端查询接口与前端展示页面。

**数据流**：
1. 定时任务触发 → 通过 C-SDK `GetChatData` 按 seq 增量拉取所有聊天数据（混合单聊+群聊）
2. 对每条消息：Base64 decode `encrypt_random_key` → RSA PKCS1 解密 → 得到 `encrypt_key` → 调用 C-SDK `DecryptData` 解密消息正文
3. 从解密消息中提取所有 unique `roomid`（非空即群聊），去重后逐个调用外部群管理 API `POST /cgi-bin/externalcontact/groupchat/get` 获取群详情+成员列表，筛选出 `jiedanzhuli6` 所在的群
4. 从全量解密消息中过滤：仅保留上述群的群聊消息 + `msgtype=text/image`
5. 按 `msgtime` 归属到对应日历日期，按 `(collect_date, roomid)` 维度存入 `chat_record_days` 表
6. 标记 `collect_date` 为"已采集"（记录到 `collection_tracker` 表）
7. 检查 `(today-5) ~ (today-2)` 之间是否有缺失的日期，如有则补拉
8. FastAPI 查询端点向前端提供只读查询

**技术约束**：
- 企微 C-SDK 是 Linux x86_64 `.so`，部署在 Docker (Linux) 容器中；macOS 开发环境无法加载 `.so`，需优雅降级。
- `GetChatData` 通过 `seq`（单调递增 64 位无符号整数）增量拉取，不可按时间或群聊过滤——所有消息混合返回，需拉取后自行过滤。
- **重要限制**：获取会话记录内容不能超过最近 5 天（官方约束）。
- 目前项目尚无企微相关任何代码。

## Goals / Non-Goals

**Goals:**

- 在 `scheduler/` 下新建 `chat_sync/` 包，封装拉取+解密+过滤+持久化全部逻辑，与 FastAPI 业务层解耦。
- 集成企微 C-SDK（ctypes 封装 `libWeWorkFinanceSdk_C.so`），提供 `Init`/`GetChatData`/`DecryptData`/`NewSlice`/`FreeSlice`/`GetMediaData` 等核心函数绑定。
- 实现 RSA PKCS1 解密 `encrypt_random_key`（支持 PEM 格式 2048-bit 私钥文件）。
- 定时任务每天通过 C-SDK `GetChatData` 增量拉取所有消息，从解密消息中自动发现 `jiedanzhuli6` 所在的群聊，过滤出前一天（00:00:00~23:59:59）的 text/image 消息。
- **容错重试**：任务具备补拉能力，当前置日期因故障缺失时，后续成功运行后自动补拉缺失日期的数据（不超过 5 天限制）。
- 消息类型过滤：只保留文本（`msgtype == "text"`）和图片（`msgtype == "image"`），丢弃表情（`emotion`）及其他类型。
- 数据按"天 + 群 id"维度存储，一天一群一行，当日消息以 JSON 数组压缩存于单字段。
- 后端提供只读查询端点（POST）：按天/按群筛选聊天记录。
- 前端新增独立页面，支持按天和按群筛选，文本直接渲染、图片用 `sdkfileid` 提供预览。
- macOS 开发环境下 SDK 不可用时日志告警并跳过，不阻塞系统启动。

**Non-Goals:**

- 不实现实时拉取/推送，仅每日定时全量补拉前一天数据。
- 不采集表情、语音、视频、文件、链接等非文本/图片消息。
- 不实现图片文件下载（仅存储 `sdkfileid`，后续可按需通过 `GetMediaData` 下载）。
- 不做图片 OCR / 内容分析。
- 不做前端根目录红线外的修改。
- 不涉及 Dockerfile 修改（放入独立 change）。

## Data Sources & Interfaces（来自官方文档）

### 接口 1：获取会话内容（C-SDK GetChatData）

- **用途**：拉取所有消息（单聊+群聊混合），按 seq 单调递增返回
- **函数签名**：`int GetChatData(WeWorkFinanceSdk_t* sdk, unsigned long long seq, unsigned int limit, const char *proxy, const char* passwd, int timeout, Slice_t* chatDatas)`
- **返回格式**（JSON）：
```json
{
  "errcode": 0,
  "errmsg": "ok",
  "chatdata": [
    {
      "seq": 196,
      "msgid": "CAQQ2fbb4QUY0On2rYSAgAMgip/yzgs=",
      "publickey_ver": 3,
      "encrypt_random_key": "...",
      "encrypt_chat_msg": "..."
    }
  ]
}
```
- **重要约束**：`limit` 最大 1000，不能拉取超过 5 天的数据范围
- **限频**：由 C-SDK 内部处理，调用方无需关心 HTTP 限频

### 接口 2：获取客户群列表与详情（REST API — 客户群管理）

**用途**：查询外部客户群的基本信息（群名、群主、成员列表），用于从 C-SDK 拉取的消息中识别 `jiedanzhuli6` 所在的群。

**2a. 获取客户群列表**（备用接口）
- **请求方式**：`POST https://qyapi.weixin.qq.com/cgi-bin/externalcontact/groupchat/list?access_token=TOKEN`
- **请求体**：
```json
{ "status_filter": 0, "owner_filter": { "userid_list": ["jiedanzhuli6"] }, "limit": 1000 }
```
- **返回字段**：`group_chat_list[{chat_id, status}]`、`next_cursor`
- **注意**：`owner_filter` 按**群主**过滤。因 `jiedanzhuli6` 是群成员而非群主，此接口返回空 — 群列表实际通过 C-SDK 消息中提取的 unique `roomid` 获得。

**2b. 获取群聊详情**（核心接口）
- **请求方式**：`POST https://qyapi.weixin.qq.com/cgi-bin/externalcontact/groupchat/get?access_token=TOKEN`
- **请求体**：`{"chat_id": "wrOgQhDgAAMYQiS5ol9G7gK9JVAAAA", "need_name": 1}`
- **响应字段**：
  - `group_chat.chat_id` / `name` / `owner` / `create_time` / `notice`
  - `group_chat.member_list[]`: `userid`、`type`（1=企业成员, 2=外部联系人）、`join_time`、`name`
  - `group_chat.admin_list[]`: `userid`
- **鉴权**：需使用「可调用应用」列表中的自建应用 secret 获取 access_token
- **限频**：参考企业微信 REST API 常规限频

**核心流程**：
```
从 C-SDK 解密消息中提取 unique roomid →
对每个 roomid 调用 groupchat/get 获取群详情+成员列表 →
检查 member_list 中是否有 userid=jiedanzhuli6 →
保留该群的 roomid 用于后续消息过滤
```

### 加密解密机制

- `GetChatData` 返回的每条消息含 `encrypt_random_key`（Base64 编码的 RSA 密文）+ `encrypt_chat_msg`（消息密文）
- **解密步骤**：
  1. Base64 decode `encrypt_random_key` → 得到 RSA 密文字节
  2. 使用企业 RSA 私钥（2048-bit, PKCS1 填充）解密该密文 → 得到 `encrypt_key`（明文对称密钥）
  3. 调用 C-SDK `DecryptData(encrypt_key, encrypt_chat_msg, &msg)` → 得到明文消息 JSON
- **注意**：实际消息内容的对称解密由 C-SDK 内部 `DecryptData` 完成，调用方只需提供 RSA 解密后的 `encrypt_key`

### 解密后消息数据结构

**通用字段**（所有消息类型共有）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `msgid` | string | 消息 ID |
| `action` | string | `send`（发送）/ `recall`（撤回） |
| `from` | string | 发送者 userid |
| `tolist` | array | 接收方列表（内部群为 userid，外部群含 external_userid） |
| `roomid` | string | **群聊消息的群 id，单聊为空字符串** |
| `msgtime` | int64 | 消息发送时间戳，UTC，毫秒 |
| `msgtype` | string | 消息类型 |

**msgtype 枚举**：`text`, `image`, `emotion`, `voice`, `video`, `card`, `location`, `file`, `link`, `weapp`, `chatrecord`, `collect`, `redpacket`, `meeting`, `docmsg`, `markdown`, `news`, `calendar`, `mixed`, `revoke`, `agree`, `disagree`, `sphfeed`, `voiptext`, `qydiskfile`, `solitaire`, `note`, `meeting_voice_call`, `voip_doc_share`

**文本消息**：`text.content` — 文本内容
**图片消息**：`image.md5sum`, `image.filesize`, `image.sdkfileid` — **注意：图片是 sdkfileid，不是 URL**
**表情消息**：`emotion.type`, `emotion.md5sum`, `emotion.sdkfileid` — **需过滤丢弃**

## Decisions

### D1. 拉取+解密逻辑独立成包，置于 scheduler 目录下

**选择**：在 `scheduler/chat_sync/` 建 Python 子包，内含全部采集逻辑，对外暴露 `sync_chat_records()` 编排入口。

**理由**：
- 解密与拉取是后台数据采集职责，与 FastAPI 请求-响应模型无关。
- 放 scheduler 目录与定时任务同生命周期，启动/关闭一致。
- FastAPI 层只需关注展示查询，不依赖 `.so` 文件。

### D2. 复用现有 Asyncz + RedisStore 调度框架

**选择**：在 `scheduler/scheduler.py` 的 `register_tasks` 中新增 cron 任务，调用 `scheduler.chat_sync.sync_chat_records()`。

**理由**：项目已具备 Asyncz + RedisStore，无需引入新调度库。复用 `max_instances=1`、`coalesce=True` 等配置保证分布式互斥。

### D3. 采集流程：从 archive 发现群聊 → 按日期分组 → 容错补拉

**选择**：编排入口执行以下流程：
1. **拉取所有新消息**：通过 C-SDK `GetChatData(seq=last_seq, limit=1000)` 循环拉取直到无新数据
2. **解密每条消息**：RSA 解密 → `DecryptData` 得到明文 JSON
3. **提取群聊列表**：收集所有 `roomid != ""` 的唯一值
4. **获取群详情**：对新发现的 roomid 调用外部群管理 API `POST /cgi-bin/externalcontact/groupchat/get` 获取群名称、成员列表
5. **筛选用户群聊**：检查 `member_list` 中是否有 `userid=jiedanzhuli6`（`type=1` 企业成员），仅保留匹配的群
6. **消息过滤**：仅保留 `msgtype=text/image` 的消息
7. **按日期分组**：根据 `msgtime` 将消息归属到对应的日历日期
8. **确定需要采集的日期**：
   - 优先处理前一天（默认目标）
   - 检查 `collection_tracker` 表，找出 `(today-5)` 到 `(today-2)` 之间未采集的日期
9. **持久化**：对有消息的 `(collect_date, roomid)` 写入 `chat_record_days` 表（upsert）
10. **标记完成**：将成功采集的日期写入 `collection_tracker` 表

**理由**：
- `GetChatData` 不支持按群聊或时间过滤，必须先拉取全部消息再自行过滤。
- 群聊列表从 archive 数据中动态发现，无需硬编码或手动配置。
- 群聊详情（名称、成员列表）通过外部群管理 REST API 获取，群列表从消息数据中动态发现。

### D4. 存储按"天 + 群 id"维度组织，单行 JSON 数组存消息

**选择**：新建 `chat_record_days` 表，以 `(collect_date, roomid)` 为唯一维度，一天一群一行；当日该群所有消息以 JSON 数组压缩存于 `messages_json` 字段。

**理由**：
- 与定时任务"按天拉取"天然对齐。
- 按天+群查询是前端主要筛选维度，存储方式使查询直接命中行，无需跨行聚合。
- 复用项目现有 `conversations.messages_json` 压缩存储模式，代码模式一致。
- 数据不可变（历史记录不会修改写），JSON 字段无需关系范式化。

**字段设计**：

`chat_record_days` 表：
- `id` (int PK, autoincrement)
- `collect_date` (date) — 采集日期（如 2026-07-12）
- `roomid` (varchar 255) — 企微群聊 ID
- `room_name` (varchar 255, nullable) — 群名称（从外部群管理 API `groupchat/get` 获取）
- `message_count` (int) — 该日该群消息数
- `messages_json` (JSON) — 消息数组，每项包含：
  - `msgid` — 消息 ID
  - `from_user` — 发送者 userid
  - `msgtype` — `text` 或 `image`
  - `content` — 文本内容（仅 msgtype=text 时）
  - `sdkfileid` — 图片 fileid（仅 msgtype=image 时），后续可用 `GetMediaData` 下载
  - `msgtime` — 消息时间戳（毫秒）
- `created_at`, `updated_at`, `is_deleted`（继承 BaseModelMixin）

### D5. 消息类型过滤：只保留文本和图片，丢弃表情

**选择**：解密后按 `msgtype` 字段过滤。仅 `msgtype == "text"` 和 `msgtype == "image"` 保留入库；`emotion`、`voice`、`video`、`file`、`link` 等全部丢弃。

**理由**：用户明确要求"暂时只收集文本和图片、表情不要"。

### D6. FastAPI 层只做只读展示查询

**选择**：新增端点（全部 POST）：
- `POST /chat-records/groups` — 获取有数据的群聊列表（支持按日期筛选，返回 roomid/room_name/日期范围等）
- `POST /chat-records/messages` — 按 `collect_date` + `roomid` 获取消息列表

端点调用 service → repository → model 查询 DB，不触发拉取。

**理由**：遵守项目分层，与拉取/解密逻辑完全解耦。

### D7. 前端新增独立页面，支持按天和按群筛选

**选择**：新增 `src/views/chat-records/ChatRecordView.vue`（懒加载），页面顶部筛选区用 Naive UI 的 `NDatePicker`（按天）+ `NSelect`（群聊下拉），下方消息列表文本直接渲染、图片存 `sdkfileid` 可后续通过 `GetMediaData` 下载展示。路由 `/chat-records`，菜单项归入"会话挖掘"分组。

**理由**：与现有前端模式一致（全部 POST、`ApiResult` 解包、`NMenu` 配置）。

### D8. macOS 开发环境优雅降级

**选择**：`sdk_wrapper.py` 在加载 `.so` 时捕获 `OSError`/`FileNotFoundError`，检测到 `.so` 不可用时设置全局标志位。定时任务执行时检查该标志，不可用时记录 warning 日志并跳过执行。

**理由**：macOS 无法加载 Linux `.so`，不影响开发者日常启动和调试其他功能。

### D9. 群聊来源：从 archive 消息数据中动态发现

**选择**：不依赖预设群聊列表，而是通过扫描 `GetChatData` 返回消息中的 `roomid` 字段动态发现群聊。对新发现的 roomid 调用外部群管理 API `groupchat/get` 补充详情。

**理由**：
- 存档 API 没有"获取指定用户的群聊列表"接口。
- 群聊 ID（roomid）只能从解密后的消息数据中提取。
- 首次运行可能历史数据较多，后续增量运行只需处理新出现的 roomid。

### D10. 图片存储策略：存储 `sdkfileid`，按需下载

**选择**：图片消息仅存储 `image.sdkfileid` 字段，不自动下载图片文件。后续可根据需要在前端点击时触发下载，或离线批量下载。

**理由**：
- `sdkfileid` 是企微 SDK 的媒体文件标识，可通过 `GetMediaData` 下载。
- 自动下载所有图片会增加存储成本和拉取时间。
- 用户目前只要求"展示"，未要求图片本地化。

### D11. 容错重试：补拉缺失日期

**选择**：引入 `collection_tracker` 表追踪各日期的采集状态。每次运行执行以下逻辑：
1. **确定目标日期列表**：
   - 主要目标：前一天（`today - 1 day`）
   - 补拉目标：`(today - 5 days)` 到 `(today - 2 days)` 之间 `collection_tracker` 中不存在的日期
2. **消息按日期归属**：解密后的消息按 `msgtime` 的日期值分组，仅保留属于上述目标日期的消息
3. **持久化与标记**：将消息写入 `chat_record_days` 表后，将日期写入 `collection_tracker`

**示例**（假设 7月4日 1AM 运行）：
- 主要目标：采集 7月3日 数据
- 若 7月2日 因之前故障未采集且 7月3日 采集成功 → 在同一个运行中补拉 7月2日 数据
- 7月5日 1AM：采集 7月4日 数据 + 检查 7月2日 是否仍需补拉

**理由**：
- 符合用户要求的"故障→后续补拉"策略。
- seq 增量拉取获取了所有新消息，按日期过滤即可覆盖多个日期。
- `collection_tracker` 表轻量、查询快，无需额外服务。

## Deployment

### Docker 构建

`libWeWorkFinanceSdk_C.so` 需要复制到 `backend/lib/` 目录，并确保 Docker 镜像中包含该文件。构建时需注意：
- `.so` 是 Linux x86_64 架构，与 Docker 容器架构一致。
- 需要设置 `LD_LIBRARY_PATH` 或在 Python 中指定绝对路径加载。

### 环境变量

需配置（敏感信息，不提交 git）：
- `WEWORK_CORPID` — 企业 ID
- `WEWORK_CONTACT_SECRET` — 会话存档 Secret（用于 C-SDK Init；如需用同一 secret 获取 access_token，也复用此值）
- `WEWORK_CORP_SECRET` — 外部群管理 API 对应应用的 Secret（可选，若与 CONTACT_SECRET 不同则需单独配置；用于 `POST /cgi-bin/gettoken` 获取 access_token）
- `WEWORK_RSA_PRIVATE_KEY_PATH` — RSA 私钥文件路径（PEM 格式，2048-bit PKCS1）
- `WEWORK_SDK_LIB_PATH` — SDK 库文件路径（默认 `./lib/libWeWorkFinanceSdk_C.so`）
- `WEWORK_TIMEOUT` — C-SDK 超时（秒，默认 30）
- `WEWORK_TARGET_USERID` — 指定采集的企微 userid（当前值：`jiedanzhuli6`）

### 新增表

`collection_tracker` 表：
- `id` (int PK, autoincrement)
- `collect_date` (date, UNIQUE) — 已成功采集的日期
- `status` (varchar 32) — `success` / `partial`（标记是否完整）
- `message_count` (int) — 该日总采集消息数
- `created_at`, `updated_at` — 时间戳

## Risks / Trade-offs

- **[`.so` 平台绑定]** Linux x86_64 库，macOS 无法开发调试 → **缓解**：优雅降级 + 日志告警。
- **[5 天数据限制]** 不能拉取超过 5 天的数据 → **缓解**：每日运行一次，每次增量拉取 < 24h 数据，远低于 5 天限制。
- **[首次运行数据量大]** seq=0 开始，首次可能拉取大量历史数据 → **缓解**：分页拉取（limit=1000），首次执行可能耗时较长，可在非高峰时段手动触发。
- **[群详情访问限制]** 调用 `groupchat/get` 要求群主在应用可见范围内 → **缓解**：应用可见范围需包含所有目标群的群主；若某个群无法访问，跳过该群但记录 warn 日志。
- **[RSA 私钥管理]** 私钥泄露可解密所有历史消息 → **缓解**：私钥从文件路径读取，不写入环境变量值；生产环境挂载为 Docker Secret。

## Migration Plan

1. 复制 `libWeWorkFinanceSdk_C.so` 到 `backend/lib/`
2. 实现 `scheduler/chat_sync/` 包（sdk_wrapper → crypto → fetcher → filter → persister）
3. 新增 `app/models/chat_record.py` 和 `app/models/collection_tracker.py` 并在 `models/__init__.py` 注册
4. 执行 `alembic revision --autogenerate -m "add chat_record_days and collection_tracker"` 生成迁移
5. 执行 `alembic upgrade head` 建表
6. 在 `scheduler/scheduler.py` 注册定时任务
7. 实现后端查询接口（endpoint → service → repository）
8. 实现前端页面（API 模块 → 视图 → 路由 → 菜单）
9. 企微配置写入 `.env.development`
10. 运行 `ruff format` + `ruff check` + `pytest` 质量检查

**回滚**：移除 `scheduler/chat_sync/`、删除模型/端点/前端页面、`alembic downgrade` 回退迁移、移除配置项。

## 已解决的所有 Open Questions

| 编号 | 问题 | 结论 |
|------|------|------|
| OQ1 | 数据来源平台与接口 | **企业微信会话内容存档** + **客户群管理 API**。聊天记录：C-SDK `GetChatData`（91774）；群信息：`POST /cgi-bin/externalcontact/groupchat/get`；群列表从 archive 消息中动态发现 |
| OQ2 | 解密算法 | **RSA PKCS1 (2048-bit)** 解密 `encrypt_random_key`，然后调用 C-SDK `DecryptData`。对称解密由 SDK 内部完成 |
| OQ3 | 指定用户 | userid = `jiedanzhuli6`，通过 `WEWORK_TARGET_USERID` 环境变量配置 |
| OQ4 | 消息数据结构 | 单聊 `roomid=""`，群聊 `roomid` 有值；`msgtype` 含 text/image/emotion 等 30+ 类型；图片字段为 `sdkfileid` 非 URL |
| OQ5 | 图片处理 | 存储 `sdkfileid`，不自动下载；后续可通过 `GetMediaData` 按需下载 |
| OQ6 | 执行时间&重试 | 每日凌晨 1 点执行，拉取前一天数据；失败时后续运行成功后可补拉（不超过 5 天限制） |
| OQ7 | 限频策略 | 外部群管理 API 参考企微 REST API 常规限频；C-SDK GetChatData 限频 4000次/分钟（由 SDK 内部处理）；分批拉取间隔 500ms 可避免触发限频 |
