# GMCustomerService 项目概览

> **最后更新**: 2026-07-24
> **项目名称**: 管麦智能客服后台管理系统 (GMCustomerService)
> **架构模式**: Monorepo 全栈应用

---

## 1. 项目背景

GMCustomerService 是一个面向**企业微信（WeCom）生态的 AI 智能客服系统**，核心目标是：

- **群聊监控与分析**：通过企业微信会话存档 API 拉取外部群聊记录，存储并供管理员检索、分析。
- **AI 智能对话**：基于 LangGraph Agent + LLM 构建可配置的 AI 客服 Agent，支持实时 WebSocket 对话。
- **知识库管理**：支持 TXT/CSV/Excel 文件导入，经文本分割 → 向量化(阿里百炼 text-embedding-v3) → 存入 PostgreSQL + Qdrant 向量数据库，为 AI 回答提供 RAG 检索能力。
- **异步任务编排**：基于 Redis Streams + FastStream 实现 Agent 推理、对话持久化、知识导入三类异步任务的解耦与可靠消费。
- **后台管理**：完整的用户/角色/注册码权限体系，支持多租户洞察、客服语气配置、模拟测试等运营功能。

系统设计为 **4 个独立进程**协同工作：FastAPI Web 服务、FastStream 消费者、Asyncz 定时调度器、Vue 3 前端。

---

## 2. 技术栈

### 2.1 后端

| 类别 | 技术 | 版本 | 用途 |
|------|------|------|------|
| **语言** | Python | ≥3.12.7 | 主语言 |
| **Web 框架** | FastAPI | ≥0.139.0 | REST API + WebSocket |
| **ASGI 服务器** | Uvicorn | ≥0.50.0 | 服务运行 |
| **ORM** | SQLAlchemy 2.0 (async) | ≥2.0.51 | 数据库访问 |
| **数据库驱动** | asyncpg | ≥0.31.0 | PostgreSQL 异步驱动 |
| **数据库迁移** | Alembic (async) | ≥1.18.5 | Schema 版本管理 |
| **向量数据库** | Qdrant | ≥1.18.0 | 知识库语义检索 |
| **缓存/队列** | Redis | 5.0-8.0 | 缓存 + Streams 消息队列 |
| **消息队列框架** | FastStream (Redis) | ≥0.5.0 | 异步任务消费 |
| **AI Agent 编排** | LangGraph | ≥1.2.7 | 客服 Agent 状态图 |
| **LLM 客户端** | LangChain OpenAI | ≥0.3.0 | 大模型调用 |
| **文本分割** | LangChain Text Splitters | ≥1.1.0 | 知识库导入 |
| **配置管理** | pydantic-settings | ≥2.14.2 | 多环境配置 |
| **认证** | PyJWT + Passlib (bcrypt) | ≥2.10.0 | JWT + 密码哈希 |
| **日志** | Loguru | ≥0.7.3 | 结构化 JSON 日志 |
| **定时任务** | Asyncz | ≥0.15.0 | 每日群聊同步 |
| **序列化** | Protobuf + msgpack | ≥5.0 / ≥1.1 | 任务消息 + WebSocket |
| **HTTP 客户端** | httpx | ≥0.28.1 | 异步 HTTP 请求 |
| **Excel 解析** | openpyxl | ≥3.1.0 | 知识库 Excel 导入 |
| **包管理器** | uv | 0.6 | 依赖管理 |
| **格式化/检查** | ruff | ≥0.15.20 | 代码质量 |
| **测试** | pytest + pytest-asyncio + pytest-cov | ≥9.1.1 | 测试框架 |

### 2.2 前端

| 类别 | 技术 | 版本 | 用途 |
|------|------|------|------|
| **语言** | TypeScript (strict) | ~5.6.3 | 主语言 |
| **UI 框架** | Vue 3 (Composition API) | ^3.5.13 | 组件化 UI |
| **路由** | Vue Router 4 | 4.x | 客户端路由 |
| **UI 组件库** | Naive UI | ^2.40.1 | 中后台组件 |
| **图标** | @vicons/antd | ^0.13.0 | Ant Design 图标集 |
| **HTTP 客户端** | Axios | ^1.18.1 | API 请求 |
| **WebSocket 序列化** | @msgpack/msgpack | ^3.1.3 | 二进制 WS 协议 |
| **CSS 框架** | Tailwind CSS v4 | ^4.3.2 | 原子化 CSS |
| **构建工具** | Vite | ^6.0.7 | 开发/构建 |
| **包管理器** | Yarn (Berry) | 4.5.3 | 依赖管理 |
| **Node 运行时** | Node.js | ≥20 / 固定 v22.21.1 | 运行环境 |
| **格式化** | Prettier | ^3.9.4 | 代码格式化 |
| **检查** | ESLint (flat config) | ^10.6.0 | 代码检查 |
| **单元测试** | Vitest + @vue/test-utils + jsdom | ^4.1.10 | 单元测试 |
| **E2E 测试** | Playwright | ^1.61.1 | 端到端测试 |

### 2.3 基础设施

| 组件 | 用途 |
|------|------|
| **PostgreSQL** | 主数据库 (连接: `REDACTED`) |
| **Redis** | 缓存 (db 0) + 消息队列 Streams (db 1) |
| **Qdrant** | 向量数据库，知识库语义检索 (cosine 距离, 1024 维) |
| **企业微信 C SDK** | 会话存档拉取与解密 (`libWeWorkFinanceSdk_C.so`) |
| **阿里百炼 API** | 文本向量化模型 (`text-embedding-v3`) |
| **LLM API** | OpenAI 兼容接口 (可配置为 DeepSeek 等) |

---

## 3. 系统架构图

```mermaid
graph TB
    subgraph "客户端层"
        Browser["浏览器<br/>Vue 3 + Naive UI"]
    end

    subgraph "前端服务 (Vite Dev / Nginx Prod)"
        FE["前端静态资源<br/>Vite HMR 开发 / Nginx 生产"]
    end

    subgraph "后端服务层 (独立进程)"
        API["FastAPI Web 服务<br/>Uvicorn ASGI<br/>:8000"]
        Consumer["FastStream 消费者<br/>Redis Streams<br/>3 个消费组"]
        Scheduler["Asyncz 定时调度器<br/>每日凌晨 1:00<br/>群聊同步"]
    end

    subgraph "消息中间件"
        Redis["Redis<br/>db0: 缓存<br/>db1: Streams 队列"]
    end

    subgraph "数据存储"
        PG[("PostgreSQL<br/>gmcs 数据库<br/>9 个业务表")]
        Qdrant[("Qdrant<br/>向量数据库<br/>1024 维")]
    end

    subgraph "外部服务"
        LLM["LLM API<br/>OpenAI 兼容接口"]
        Embedding["阿里百炼<br/>text-embedding-v3"]
        WeCom["企业微信<br/>会话存档 SDK<br/>群详情 API"]
    end

    Browser <-->|"HTTP / WebSocket"| FE
    FE -->|"REST API /api/*"| API
    FE -->|"WebSocket /ws/chat"| API
    API -->|"发布任务 (XADD)"| Redis
    Redis -->|"消费任务 (XREADGROUP)"| Consumer
    Consumer -->|"LLM 推理"| LLM
    Consumer -->|"回调 webhook"| API
    API -->|"读写"| PG
    API -->|"向量检索/存储"| Qdrant
    Consumer -->|"读写对话"| PG
    Consumer -->|"知识入库"| PG
    Consumer -->|"知识向量存储"| Qdrant
    API -->|"向量化请求"| Embedding
    Scheduler -->|"拉取群聊"| WeCom
    Scheduler -->|"存储群聊"| PG
    Scheduler -->|"获取群详情"| WeCom
```

---

## 4. 数据流图

### 4.1 核心业务流程

```mermaid
flowchart LR
    subgraph "用户交互"
        A1["管理员操作<br/>后台界面"]
        A2["企微用户消息<br/>外部群聊"]
    end

    subgraph "数据采集"
        B1["REST API 请求<br/>FastAPI Endpoint"]
        B2["定时同步<br/>Asyncz Scheduler"]
        B3["WebSocket 实时<br/>/ws/chat"]
    end

    subgraph "异步处理"
        C1["Agent 任务队列<br/>task_stream"]
        C2["持久化队列<br/>persist_stream"]
        C3["知识导入队列<br/>knowledge_import_stream"]
    end

    subgraph "数据存储"
        D1[("PostgreSQL<br/>用户/对话/知识/群聊")]
        D2[("Qdrant<br/>知识向量")]
        D3[("Redis<br/>缓存/序列号")]
    end

    subgraph "AI 服务"
        E1["LLM 大模型<br/>Agent 推理"]
        E2["Embedding 服务<br/>文本向量化"]
    end

    A1 --> B1
    A2 --> B2
    A1 --> B3

    B1 -->|"知识导入"| C3
    B1 -->|"发送消息"| C1
    B1 -->|"对话保存"| C2
    B3 -->|"实时对话"| C1

    C1 -->|"Agent 推理"| E1
    C3 -->|"文本向量化"| E2

    C1 --> D1
    C2 --> D1
    C3 --> D1
    C3 --> D2
    B2 --> D1
    B1 --> D1
    B1 --> D3
```

### 4.2 AI 对话流程 (WebSocket)

```mermaid
sequenceDiagram
    actor User as 管理员 (浏览器)
    participant WS as WebSocket<br/>/ws/chat
    participant API as FastAPI
    participant Redis as Redis Streams
    participant Consumer as FastStream Consumer
    participant LLM as LLM API
    participant DB as PostgreSQL

    User->>WS: WebSocket 连接 (msgpack)
    WS->>WS: 认证状态机 (AUTH msg)
    WS-->>User: 认证成功 (WELCOME)

    User->>WS: 发送消息 (MESSAGE msg)
    WS->>API: 发布 Agent 任务 (XADD task_stream)
    API->>API: 先插入 placeholder 消息对
    API-->>WS: REPLY (msg_id 已确认)

    Redis-->>Consumer: 消费 task_stream (protobuf)
    Consumer->>LLM: 调用 LLM 推理
    LLM-->>Consumer: 返回 AI 回复
    Consumer->>DB: UPDATE 替换 placeholder
    Consumer->>API: 回调 webhook (可选)
    API-->>WS: 推送完成通知
    WS-->>User: 显示 AI 回复
```

### 4.3 群聊同步流程

```mermaid
sequenceDiagram
    participant Scheduler as Asyncz Scheduler
    participant SDK as 企微 C SDK
    participant API as 企微群详情 API
    participant DB as PostgreSQL
    participant Redis as Redis

    Note over Scheduler: 每日凌晨 1:00 触发

    Scheduler->>SDK: 初始化 SDK (加载 .so)
    Scheduler->>SDK: 拉取昨日群聊记录 (seq 分页)
    SDK-->>Scheduler: 加密的聊天数据

    Scheduler->>Scheduler: RSA 解密消息
    Scheduler->>Scheduler: 过滤/分类 (robot/employee/customer)

    loop 对每个群
        Scheduler->>API: 获取群详情 (name, members)
        API-->>Scheduler: 群信息
    end

    Scheduler->>DB: UPSERT chat_record_days
    Scheduler->>DB: UPSERT wecom_external_users
    Scheduler->>DB: 更新 collection_tracker (seq checkpoint)

    Note over Scheduler: 同步完成
```

### 4.4 知识库导入流程

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant API as FastAPI
    participant Redis as Redis Streams
    participant Consumer as FastStream Consumer
    participant Strategy as 导入策略
    participant Embedding as 阿里百炼 Embedding
    participant PG as PostgreSQL
    participant Qdrant as Qdrant

    Admin->>API: POST /knowledge/import (multipart file)
    API->>API: 保存文件到 uploads/
    API->>Redis: XADD knowledge_import_stream
    API-->>Admin: 返回 task_id (异步处理)

    Redis-->>Consumer: 消费 knowledge_import_stream
    Consumer->>Strategy: 按文件类型选择策略 (TXT/CSV/Excel)
    Strategy->>Strategy: 文本分割 (FAQ 结构化 或 RecursiveCharacterTextSplitter)
    Strategy-->>Consumer: 返回 chunks 列表

    loop 每个 chunk
        Consumer->>Consumer: MD5 去重检查
        Consumer->>Embedding: 调用 text-embedding-v3
        Embedding-->>Consumer: 1024 维向量
        Consumer->>PG: INSERT knowledge (content + metadata)
        Consumer->>Qdrant: UPSERT 向量
    end

    Consumer->>Consumer: 清理临时文件
```

---

## 5. 模块说明

### 5.1 后端模块 (`backend/`)

#### 5.1.1 核心基础设施 (`app/core/`)

| 模块 | 文件 | 功能 |
|------|------|------|
| 配置管理 | `config.py` | pydantic-settings 多环境加载 (`.env.{APP_ENV}`) |
| 数据库引擎 | `database.py` | SQLAlchemy 全局 async engine 单例 + session 工厂 |
| Redis 客户端 | `redis.py` | 模块级单例，支持 Lua 脚本、自动重连 |
| Qdrant 客户端 | `qdrant.py` | 向量数据库连接，自动创建 collection |
| 异常体系 | `exceptions.py` | AppException 基类 + 4 个全局异常处理器 |
| 常量定义 | `constants.py` | ErrorCode 业务错误码枚举 + 分页默认值 |

#### 5.1.2 数据模型 (`app/models/`) — 9 个表

| 模型 | 表名 | 说明 |
|------|------|------|
| User | `users` | 系统用户 (username, password_hash, role_id) |
| Role | `roles` | RBAC 角色 (name, code, is_admin) |
| RegistrationCode | `registration_codes` | 注册授权码 (code, quantity, status) |
| Conversation | `conversations` | AI 对话会话 (session_id, messages_json) |
| Knowledge | `knowledges` | 知识库条目 (content_md5, question, answer, status) |
| ChatRecordDay | `chat_record_days` | 企微群聊记录按日聚合 |
| WecomExternalUser | `wecom_external_users` | 企微外部联系人主数据 |
| CollectionTracker | `collection_tracker` | 群聊同步进度追踪 (seq checkpoint) |

> 所有模型均支持逻辑删除 (`is_deleted`)，通过 `ActiveQuery` 自动过滤。

#### 5.1.3 API 端点 (`app/api/endpoints/`) — 10 个模块

| 模块 | 核心端点 | 说明 |
|------|----------|------|
| `health.py` | `GET /health` | 健康检查 |
| `auth.py` | `POST /login, /register, /me, /change-password` | 认证与注册 |
| `chat_ws.py` | `WebSocket /ws/chat` | 实时 AI 对话 (msgpack 协议) |
| `users.py` | `GET/PATCH/DELETE /users` | 用户 CRUD |
| `roles.py` | `GET/POST/PATCH/DELETE /roles` | 角色 CRUD |
| `registration_codes.py` | `GET/POST/DELETE /registration-codes` | 注册码管理 |
| `conversations.py` | `POST /conversations/*` | 对话会话管理 |
| `chat_record.py` | `GET /chat-records/*` | 群聊记录查询 |
| `knowledge.py` | `POST /knowledge/*` | 知识库管理 + 文件导入 |
| `wecom_user.py` | `POST /wecom-user/*` | 企微外部用户管理 |

#### 5.1.4 服务层 (`app/services/`)

| 服务 | 核心职责 |
|------|----------|
| `auth_service.py` | 注册码验证、用户注册、登录认证、JWT 签发 |
| `password_service.py` | 密码修改、管理员重置密码 |
| `user_service.py` | 用户列表、更新、启禁用、删除 |
| `role_service.py` | 角色 CRUD，含冲突/管理员保护检查 |
| `registration_code_service.py` | 注册码生成、状态管理 |
| `knowledge_service.py` | 知识库导入编排、MD5 去重、embedding + PG + Qdrant 三写 |
| `embedding_service.py` | 阿里百炼 text-embedding-v3 调用 (1024 维) |
| `wecom_user_service.py` | 企微外部用户 CRUD |

#### 5.1.5 知识导入策略 (`app/services/knowledge_strategies/`)

采用**策略模式**，按文件类型自动选择：

| 策略 | 文件类型 | 处理方式 |
|------|----------|----------|
| `TxtStrategy` | `.txt` | FAQ 结构化识别 (`问题:/答案:` 对) → 回退 RecursiveCharacterTextSplitter |
| `CsvStrategy` | `.csv` | 识别 `text/question/answer` 列，一行为一个 chunk |
| `ExcelStrategy` | `.xlsx` | 读取首张 sheet，同 CSV 列识别逻辑 |

#### 5.1.6 AI Agent (`app/agents/`)

| 组件 | 说明 |
|------|------|
| `customer_service/state.py` | Agent 状态定义 (TypedDict) |
| `customer_service/graph.py` | LangGraph 状态图构建 |
| `customer_service/nodes.py` | Agent 节点函数 (意图识别、知识检索、回复生成) |
| `customer_service/tools.py` | Agent 工具集 (知识库检索等) |
| `llm.py` | 统一的 LLM 获取入口 (`ChatOpenAI`) |
| `runner.py` | Agent 运行器，封装图调用 |

#### 5.1.7 消费者进程 (`consumer/`)

基于 **FastStream + Redis Streams**，每条流一个消费组：

| 消费者 | 消费的 Stream | 序列化 | 职责 |
|--------|--------------|--------|------|
| `agent_task_consumer.py` | `task_stream` / `gm-workers` | **Protobuf** | LLM Agent 推理 + 回调 webhook |
| `conversation_persistence_consumer.py` | `persist_stream` / `gm-persisters` | **JSON** | 对话消息异步持久化 (FOR UPDATE 行锁) |
| `knowledge_import_consumer.py` | `knowledge_import_stream` / `knowledge-importers` | **JSON** | 知识文件解析 → 向量化 → 三写 |

核心设计模式：
- **BaseConsumer** 模板方法：解包 → 处理 → 分类结果 (SUCCESS/RETRY/DROP)
- **BrokerAdapter** 适配器模式：抽象消息中间件，先 Redis 后 RabbitMQ 平滑迁移
- **ConsumerError** 分级：PermanentError(不可恢复/丢弃) vs TransientError(可重试)

#### 5.1.8 定时调度器 (`scheduler/`)

| 模块 | 说明 |
|------|------|
| `main.py` | Asyncz 调度器入口 |
| `scheduler.py` | Cron 任务注册 (每日 1:00 AM) |
| `chat_sync/sync_task.py` | 群聊同步主流程：初始化 SDK → 拉取 → 解密 → 过滤 → 持久化 |
| `chat_sync/wework_api.py` | 企微 REST API 客户端 (access_token 缓存刷新) |
| `chat_sync/sdk_wrapper.py` | 企微 C SDK 封装 (`libWeWorkFinanceSdk_C.so`) |
| `chat_sync/decryptor.py` | RSA 消息解密 |
| `chat_sync/fetcher.py` | 聊天记录拉取与分类 |
| `chat_sync/persister.py` | 群聊数据 UPSERT 入库 |

#### 5.1.9 中间件 (`app/middlewares/`)

| 中间件 | 说明 |
|--------|------|
| CORS | 跨域配置 |
| Request ID | 请求 ID 注入 (优先执行，为日志提供上下文) |
| Request Log | 请求日志记录 |

### 5.2 前端模块 (`frontend/src/`)

#### 5.2.1 页面视图 — 15 个路由

| 路由 | 视图 | 状态 | 说明 |
|------|------|------|------|
| `/login` | `auth/LoginView.vue` | 已实现 | 登录 (记住用户名) |
| `/register` | `auth/RegisterView.vue` | 已实现 | 注册 (需注册码) |
| `/home` | `HomeView.vue` | 已实现 | 首页欢迎页 |
| `/chat-records` | `chat-records/ChatRecordView.vue` | 已实现 | 群聊记录浏览器 (日期+群列表+消息详情) |
| `/conversations` | `conversations/ConversationTestView.vue` | 已实现 | AI 对话浏览器 (Agent 切换+实时 WS 聊天) |
| `/knowledge` | `knowledge/KnowledgeView.vue` | 已实现 | 知识库管理 (搜索/导入/编辑/启禁用) |
| `/users` | `users/UserListView.vue` | 已实现 | 用户管理 CRUD |
| `/roles` | `roles/RoleListView.vue` | 已实现 | 角色权限 CRUD |
| `/registration-codes` | `registration-codes/RegistrationCodeListView.vue` | 已实现 | 注册码管理 |
| `/wecom-users` | `wecom-users/WecomUserView.vue` | 已实现 | 企微外部用户管理 |
| `/pending-qa` | `PlaceholderView.vue` | 开发中 | 待提炼问答 |
| `/tenant-profile` | `PlaceholderView.vue` | 开发中 | 画像总览 |
| `/tone-config` | `PlaceholderView.vue` | 开发中 | 语气配置 |
| `/simulate` | `PlaceholderView.vue` | 开发中 | 模拟对话 |
| `/test-records` | `PlaceholderView.vue` | 开发中 | 测试记录 |

#### 5.2.2 核心组件/模块

| 模块 | 文件 | 说明 |
|------|------|------|
| HTTP 客户端 | `api/request.ts` | Axios 实例，统一响应解包 (`{code,msg,data}`)，自动错误提示 |
| 路由守卫 | `router/index.ts` | JWT 认证检查，未登录重定向 |
| 布局 | `layouts/DefaultLayout.vue` | 侧边栏 + 顶栏 + 内容区，4 个菜单分组 |
| 认证状态 | `composables/useAuth.ts` | 单例 token/user 状态，login/logout/fetchUser |
| WebSocket | `composables/useChatWs.ts` | msgpack 二进制协议，认证状态机，心跳保活，断线重连 |
| Naive UI 注册 | `plugins/naive-ui.ts` | 组件按需注册 + 离散 API 导出 |
| 分页组件 | `components/common/Pagination.vue` | 统一分页器封装 |

---

## 6. 逻辑架构图

```mermaid
graph TB
    subgraph "表示层 (Presentation)"
        direction LR
        P1["Vue 3 组件<br/>15 个路由视图"]
        P2["Naive UI<br/>组件库"]
        P3["Composables<br/>useAuth / useChatWs"]
    end

    subgraph "通信层 (Communication)"
        direction LR
        C1["Axios<br/>REST API"]
        C2["WebSocket<br/>msgpack 协议"]
        C3["Redis Streams<br/>消息队列"]
    end

    subgraph "API 层 (API Layer)"
        direction LR
        A1["FastAPI Endpoints<br/>10 个路由模块"]
        A2["FastAPI Dependencies<br/>认证 / DB / Redis"]
        A3["Middleware<br/>CORS / RequestID / Log"]
    end

    subgraph "业务层 (Business Logic)"
        direction LR
        B1["Services<br/>10 个业务服务"]
        B2["LangGraph Agent<br/>客服状态图"]
        B3["Knowledge Strategies<br/>TXT / CSV / Excel"]
    end

    subgraph "数据访问层 (Data Access)"
        direction LR
        D1["Repositories<br/>8 个数据仓库"]
        D2["ActiveQuery<br/>自动过滤逻辑删除"]
        D3["Alembic<br/>数据库迁移"]
    end

    subgraph "持久层 (Persistence)"
        direction LR
        S1[("PostgreSQL<br/>主数据")]
        S2[("Qdrant<br/>向量数据")]
        S3[("Redis<br/>缓存 / 队列")]
    end

    subgraph "异步处理层 (Async Processing)"
        direction LR
        AS1["FastStream Consumers<br/>3 个消费组"]
        AS2["Asyncz Scheduler<br/>定时同步"]
        AS3["BaseConsumer<br/>模板方法模式"]
    end

    subgraph "外部集成 (External)"
        direction LR
        E1["LLM API<br/>OpenAI 兼容"]
        E2["阿里百炼<br/>Embedding"]
        E3["企业微信<br/>SDK + API"]
    end

    P1 --> C1
    P1 --> C2
    C1 --> A1
    C2 --> A1
    A1 --> B1
    B1 --> D1
    B1 --> B2
    B1 --> B3
    D1 --> S1
    B3 --> S1
    B3 --> S2
    B2 --> E1
    B2 --> S2
    A1 --> C3
    C3 --> AS1
    AS1 --> B1
    AS1 --> E1
    AS1 --> S2
    AS2 --> E3
    AS2 --> S1
```

---

## 7. 时序图

### 7.1 用户登录流程

```mermaid
sequenceDiagram
    actor User as 用户 (浏览器)
    participant Vue as Vue Router Guard
    participant Login as LoginView.vue
    participant Axios as Axios Interceptor
    participant API as FastAPI /login
    participant DB as PostgreSQL

    User->>Vue: 访问任意受保护页面
    Vue->>Vue: 检查 localStorage token
    alt 无 token
        Vue-->>User: 重定向 /login?redirect=原路径
    end

    User->>Login: 输入用户名/密码，点击登录
    Login->>Axios: POST /login {username, password}
    Axios->>API: HTTP Request
    API->>DB: 查询用户 (by username)
    DB-->>API: User + Role
    API->>API: bcrypt 验证密码
    API->>API: 签发 JWT token
    API-->>Axios: {code:0, data: {token, user}}
    Axios->>Axios: 解包 data，存储 token 到 localStorage
    Axios-->>Login: 返回 {token, user}
    Login->>Login: useAuth().login() 更新状态
    Login-->>User: router.push(redirect || '/home')
```

### 7.2 知识库导入与检索流程

```mermaid
sequenceDiagram
    actor Admin as 管理员
    participant View as KnowledgeView.vue
    participant API as FastAPI
    participant Redis as Redis Streams
    participant Consumer as KnowledgeImportConsumer
    participant Strategy as TxtStrategy
    participant Embedding as 阿里百炼
    participant PG as PostgreSQL
    participant Qdrant as Qdrant

    rect rgb(240, 248, 255)
        Note over Admin,Qdrant: 导入阶段
        Admin->>View: 选择文件 (.txt/.csv/.xlsx) 并上传
        View->>API: POST /knowledge/import (multipart/form-data)
        API->>API: 保存文件到 uploads/
        API->>Redis: XADD knowledge_import_stream {file_path, ...}
        API-->>View: {code:0, data: {task_id}}
        View-->>Admin: "导入任务已提交"

        Redis-->>Consumer: 消费任务
        Consumer->>Strategy: load_and_split(file_path)
        Strategy->>Strategy: FAQ 结构化 / RecursiveCharacterTextSplitter
        Strategy-->>Consumer: chunks[]

        loop 每个 chunk
            Consumer->>Consumer: MD5(content) 去重
            Consumer->>Embedding: POST /embeddings (text-embedding-v3)
            Embedding-->>Consumer: 1024 维向量
            Consumer->>PG: INSERT knowledges
            Consumer->>Qdrant: UPSERT point (id + vector + payload)
        end
        Consumer->>Consumer: os.remove(temp_file)
    end

    rect rgb(255, 248, 240)
        Note over Admin,Qdrant: 检索阶段 (Agent 对话时)
        Note over Qdrant: Agent 调用 knowledge search tool
        Qdrant->>Qdrant: 语义向量检索 (cosine 相似度)
        Qdrant-->>PG: 返回 top_k 文档 ID
        PG-->>API: 返回知识条目内容
    end
```

### 7.3 WebSocket 实时对话协议

```mermaid
sequenceDiagram
    actor User as 管理员
    participant WS as useChatWs (composable)
    participant Server as FastAPI /ws/chat
    participant Agent as LangGraph Agent
    participant LLM as LLM API

    Note over User,LLM: 连接与认证
    User->>WS: connect(token)
    WS->>Server: WebSocket 连接
    WS->>Server: msgpack: {type: "auth", data: {token}}
    Server->>Server: 验证 JWT，绑定用户身份
    Server-->>WS: {type: "welcome", data: {user}}
    WS->>WS: onWelcome() 回调 → 更新 UI

    Note over User,LLM: 心跳保活
    loop 每 30 秒
        WS->>Server: {type: "ping"}
        Server-->>WS: {type: "pong"}
    end

    Note over User,LLM: 发送消息
    User->>WS: sendMessage("你好，请帮我查一下订单")
    WS->>WS: 生成 msg_id (客户端)
    WS->>Server: {type: "message", data: {content, msg_id}}
    Server->>Server: 发布 Agent 任务到 Redis task_stream
    Server-->>WS: {type: "reply", code: 0, msg_id: 原始ID}

    Note over User,LLM: AI 回复 (异步)
    Server->>Agent: 消费 task_stream → 调用 Agent 图
    Agent->>LLM: ChatOpenAI.invoke(messages)
    LLM-->>Agent: AI 回复文本
    Agent-->>Server: 回复结果
    Server-->>WS: {type: "reply", data: {content, msg_id}}
    WS->>WS: onReply() 回调 → 渲染 AI 消息
    WS-->>User: 显示 AI 回复
```

### 7.4 异步任务消费流程 (BaseConsumer 模板方法)

```mermaid
sequenceDiagram
    participant Redis as Redis Stream
    participant Adapter as RedisStreamsAdapter
    participant Base as BaseConsumer
    participant Consumer as AgentTaskConsumer
    participant LLM as LLM API
    participant DB as PostgreSQL

    Redis-->>Adapter: XREADGROUP task_stream
    Adapter->>Base: consume(message)

    Note over Base: 模板方法：unpack → process → classify

    Base->>Consumer: unpack(raw) → TaskMessage (protobuf)
    Consumer->>Consumer: TaskMessage.ParseFromString(raw)

    Base->>Consumer: process(task_message)
    Consumer->>LLM: call_agent(session_id, content)
    LLM-->>Consumer: AI 回复

    Consumer->>DB: UPDATE conversation.messages_json
    DB-->>Consumer: OK

    Consumer-->>Base: ConsumerResult.SUCCESS

    alt 成功
        Base->>Adapter: XACK + XDEL
    else 可重试错误 (TransientError)
        Base->>Adapter: 不 ACK，等待 PEL 重试
    else 不可恢复错误 (PermanentError)
        Base->>Adapter: XACK (丢弃) + 记录死信日志
    end
```

---

## 8. 项目统计

| 维度 | 数据 |
|------|------|
| **后端测试** | 76+ pytest 用例 (覆盖率阈值 70%) |
| **前端测试** | 12+ vitest 用例 + Playwright E2E |
| **数据库迁移** | 12 个 Alembic 版本 |
| **API 端点** | 30+ 个 REST 端点 + 1 个 WebSocket |
| **数据表** | 9 个业务表 (均支持逻辑删除) |
| **Redis Streams** | 3 条流，3 个消费组 |
| **OpenSpec 规格** | 9 个活跃规格 + 7 个已归档变更 |
| **前端路由** | 15 条 (9 个已实现，5 个开发中) |
| **后端进程** | 4 个独立进程 (Web / Consumer / Scheduler / Worker) |
| **外部集成** | 3 个 (LLM / Embedding / 企业微信) |

---

> 本文档基于代码静态分析自动生成，如需更新请执行 `openspec` 流程。
