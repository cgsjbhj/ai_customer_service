# Implementation Tasks

> 实现顺序遵循依赖方向：基础设施 → 数据层 → 采集逻辑 → 展示接口 → 前端页面 → 测试 → 质量检查。
> 每个任务完成后用 `ruff format` + `ruff check` 校验对应后端文件、`npx vitest run` 校验前端。
> ⚠️ 任务前的 `>` 标注了该任务的未决依赖，需在阶段 0 确认后才可执行。

## 阶段 0：确认 Open Questions

### ✅ 全部 Open Questions 已确认

- [x] **OQ1. 数据来源接口** — **已解决**。聊天记录：C-SDK `GetChatData`；群信息：外部群管理 API `POST /cgi-bin/externalcontact/groupchat/get`；群列表从 archive 消息中动态发现
- [x] **OQ2. 解密算法** — **已解决**。RSA PKCS1 (2048-bit) 解密 `encrypt_random_key`，C-SDK `DecryptData` 完成消息解密
- [x] **OQ3. 指定用户** — **已解决**。userid = `jiedanzhuli6`，通过 `WEWORK_TARGET_USERID` 配置
- [x] **OQ4. 消息数据结构** — **已解决**。`roomid` 区分单聊/群聊；`msgtype` 枚举含 text/image/emotion 等；图片字段为 `sdkfileid`
- [x] **OQ5. 图片处理** — **已解决**。存储 `sdkfileid`，不自动下载，后续通过 `GetMediaData` 按需处理
- [x] **OQ6. 执行时间&重试** — **已解决**。每日凌晨 1 点执行，拉取前一天；支持后续补拉缺失日期（不超过 5 天限制）
- [x] **OQ7. 限频策略** — **已解决**。外部群管理 API 参考企微 REST API 常规限频；C-SDK GetChatData 限频 4000次/分钟

## 阶段 1：SDK 基础设施

- [ ] 1.1 复制 `libWeWorkFinanceSdk_C.so` 到 `backend/lib/` 目录
- [ ] 1.2 在 `app/core/config.py` 新增企微配置字段（`WEWORK_CORPID`、`WEWORK_CONTACT_SECRET`、`WEWORK_RSA_PRIVATE_KEY_PATH`、`WEWORK_SDK_LIB_PATH`、`WEWORK_TIMEOUT`、`WEWORK_TARGET_USERID`、`WEWORK_CORP_SECRET`）
- [ ] 1.3 在 `backend/.env.example` 和 `backend/.env.development` 新增企微配置模板
- [ ] 1.4 实现 `scheduler/chat_sync/__init__.py`（暴露 `sync_chat_records`）
- [ ] 1.5 实现 `scheduler/chat_sync/sdk_wrapper.py`（ctypes 封装：`SDKManager` 类，含 `load`/`init`/`get_chat_data`/`decrypt_data`/`destroy`）
- [ ] 1.6 实现 `scheduler/chat_sync/crypto.py`（RSA PKCS1 解密 `encrypt_random_key`，支持 PEM 格式 2048-bit 私钥文件）
- [ ] 1.7 实现 `scheduler/chat_sync/wework_api.py`（企微 REST API 客户端：get_access_token、get_group_detail 方法，调用 `POST /cgi-bin/externalcontact/groupchat/get`）

## 阶段 2：数据层

> 消息数据结构已通过文档确认（`roomid`、`msgtype`、`sdkfileid` 等）

- [ ] 2.1 实现 `app/models/chat_record.py` 定义 `ChatRecordDay` 模型（`chat_record_days` 表）
- [ ] 2.2 在 `app/models/__init__.py` 注册 `ChatRecordDay`
- [ ] 2.3 实现 `app/models/collection_tracker.py` 定义 `CollectionTracker` 模型（`collection_tracker` 表），注册到 `__init__.py`
- [ ] 2.4 执行 `alembic revision --autogenerate -m "add chat_record_days and collection_tracker"` 生成迁移脚本
- [ ] 2.5 执行 `alembic upgrade head` 建表
- [ ] 2.6 实现 `app/schemas/chat_record.py`（请求/响应契约）
- [ ] 2.7 实现 `app/repositories/chat_record.py`（`ChatRecordRepository`，含按天+群查询）

## 阶段 3：采集逻辑

- [ ] 3.1 实现 `scheduler/chat_sync/fetcher.py`（编排拉取流程：GetChatData → 解密 → 提取 roomid → 调用外部群 API 验证成员身份 → 过滤 text/image → 按日期分组 → 持久化）
- [ ] 3.2 实现 `scheduler/chat_sync/filter.py`（消息类型过滤：仅保留 text/image，丢弃 emotion 等）
- [ ] 3.3 实现 `scheduler/chat_sync/persister.py`（将解密后的消息写入 `chat_record_days` 表，支持 upsert）
- [ ] 3.4 实现 `scheduler/chat_sync/sync_chat_records()` 编排入口

## 阶段 4：定时任务注册

- [ ] 4.1 在 `scheduler/scheduler.py` 的 `register_tasks` 中注册 cron 任务，调用 `sync_chat_records`
- [ ] 4.2 配置 `hour=1, minute=0`（默认凌晨 1 点），添加 `replace_existing=True`

## 阶段 5：后端查询接口

- [ ] 5.1 实现 `app/services/chat_record.py`（展示查询业务逻辑）
- [ ] 5.2 实现 `app/api/endpoints/chat_records.py`：
  - `POST /chat-records/groups` — 获取有数据的群聊列表（支持按日期筛选）
  - `POST /chat-records/messages` — 按日期+群聊 ID 获取消息列表
- [ ] 5.3 在 `app/api/router.py` 注册 `chat_records` 路由

## 阶段 6：前端页面

- [ ] 6.1 实现 `src/api/modules/chat-record.ts`（封装群聊列表和消息查询 API）
- [ ] 6.2 实现 `src/views/chat-records/ChatRecordView.vue`（按天+按群筛选 + 消息列表展示）
- [ ] 6.3 在 `src/router/index.ts` 注册路由 `/chat-records`（懒加载）
- [ ] 6.4 在 `src/layouts/DefaultLayout.vue` 的 `menuOptions` 增加菜单项，归入"会话挖掘"分组

## 阶段 7：测试

- [ ] 7.1 编写 `scheduler/chat_sync/` 单元测试（mock SDK 调用，验证编排逻辑）
- [ ] 7.2 编写后端查询接口集成测试（验证端点正确返回数据）
- [ ] 7.3 编写前端组件测试（vitest，验证筛选交互和消息渲染）

## 阶段 8：质量检查

- [ ] 8.1 执行 `ruff format .` 格式化全部新增后端文件
- [ ] 8.2 执行 `ruff check .` 确保零警告
- [ ] 8.3 执行 `cd backend && .venv/bin/python3 -m pytest` 全部后端测试通过
- [ ] 8.4 执行 `cd frontend && npx vitest run` 全部前端测试通过
