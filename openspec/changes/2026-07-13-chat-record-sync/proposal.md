## Why

当前系统是 AI 客服后端，对话数据来自 LLM 交互。业务方需要接入**企微（企业微信）会话内容存档**，定时拉取指定用户所在所有群聊的前一天聊天记录，解密后持久化存储，并提供后端查询接口与前端展示页面，便于运营人员按天/按群查看群聊消息。

**架构诉求**：拉取与解密逻辑（涉及 C-SDK ctypes 封装、RSA 解密、数据过滤）是后台数据采集职责，应与 FastAPI 请求-响应模型解耦，下沉到 scheduler 独立包。FastAPI 仅做只读展示查询。

## What Changes

### 后端 — 数据采集层

- 在 `scheduler/` 下新建子包 `scheduler/chat_sync/`，封装全部拉取、解密、过滤、持久化逻辑。
  - `sdk_wrapper.py`：ctypes 封装企微 C-SDK（加载 `.so`、`Init`、`GetChatData`、`DecryptData`）
  - `crypto.py`：RSA 解密 `encrypt_random_key`
  - `fetcher.py`：编排拉取流程：先获取群聊列表 → 按群聊分批拉取前一天聊天记录
  - `filter.py`：消息类型过滤（只保留文本和图片，丢弃表情）
  - `persister.py`：将解密后的消息按"天+群 id"维度写入数据库
  - `__init__.py`：对外暴露 `sync_chat_records()` 编排入口

- 在现有 Asyncz scheduler 注册 cron 任务（每天凌晨 1 点执行），调度 `scheduler/chat_sync.sync_chat_records()`。

- 新建数据库表，按"天 + 群 id"维度存储聊天记录（一天一群一行，当日消息以 JSON 数组压缩存储）。
- 新增企微相关配置项（`WEWORK_CORPID`、`WEWORK_CONTACT_SECRET`、`WEWORK_RSA_PRIVATE_KEY_PATH` 等）。

### 后端 — 展示查询层

- 新增只读查询端点（POST，遵守项目"必须 POST"规则）：
  - `POST /chat-records/groups` — 获取群聊列表（支持按日期筛选）
  - `POST /chat-records/messages` — 按日期 + 群聊 ID 获取消息列表
- 新增 service + repository + schemas，沿用现有分层。
- 端点不触发拉取，仅做 DB 查询。

### 前端展示

- 新增 `src/views/chat-records/ChatRecordView.vue` 页面：
  - 顶部筛选区：`NDatePicker`（按天选择）+ `NSelect`（群聊下拉，数据来自群聊列表接口）
  - 下方消息列表：文本直接渲染，图片用 `NImage` 缩略图 + 预览
- 新增 `src/api/modules/chat-record.ts`：封装群聊列表与消息查询 API（全部 POST）
- 在 `src/router/index.ts` 注册路由 `/chat-records`（懒加载）
- 在 `DefaultLayout.vue` 的 `menuOptions` 增加菜单项，归入"会话挖掘"分组

## Capabilities

### New Capabilities

- `chat-record-sync`：定时拉取+解密+过滤+存储群聊聊天记录的能力
  - 企微 C-SDK 集成（ctypes 封装）
  - 每日凌晨 1 点 cron 调度
  - 消息类型过滤（仅保留文本和图片）
  - 按"天+群"维度持久化
- `chat-record-view`：聊天记录查询与展示能力
  - 后端只读查询接口（POST）
  - 前端独立页面，支持按天/按群筛选

## Impact

### 后端

- **新增**：`scheduler/chat_sync/` 子包（6 个模块）
- **新增**：`app/models/chat_record.py`（新 ORM 模型）
- **新增**：`app/schemas/chat_record.py`（请求/响应契约）
- **新增**：`app/repositories/chat_record.py`（数据访问层）
- **新增**：`app/services/chat_record.py`（展示查询业务逻辑）
- **新增**：`app/api/endpoints/chat_records.py`（查询端点）
- **修改**：`app/core/config.py`（新增企微配置字段）
- **修改**：`app/models/__init__.py`（注册新模型）
- **修改**：`app/api/router.py`（注册新路由）
- **修改**：`scheduler/scheduler.py`（注册定时任务）
- **修改**：`.env.example` / `.env.development`（新增企微配置项）
- **新增**：Alembic 迁移脚本

### 前端

- **新增**：`src/views/chat-records/ChatRecordView.vue`
- **新增**：`src/api/modules/chat-record.ts`
- **修改**：`src/router/index.ts`（新增路由）
- **修改**：`src/layouts/DefaultLayout.vue`（新增菜单项）

### 部署

- Docker 镜像需包含 `libWeWorkFinanceSdk_C.so`
- 需配置企微 corpid、secret、RSA 私钥等敏感环境变量
