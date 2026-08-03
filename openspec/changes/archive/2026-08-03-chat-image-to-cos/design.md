## Context

`daily_chat_sync`（`scheduler/chat_sync/`）当前采集链路：`SDKManager.GetChatData` 增量拉密文 → `MessageDecryptor.decrypt_raw_item` 解密 → `ChatFetcher._group_by_date` 过滤（`ALLOWED_MSGTYPES = {text, image}`，仅放行 text/image + 已知群）→ `ChatPersister.persist_by_date` upsert 到 `chat_record_days.messages_json`。

对 image 消息，`MessageDecryptor._format` 仅提取了 `sdkfileid`，**图片二进制从未下载**；前端只能看到 `content:"【图片】"` 占位。企微 C-SDK 提供媒体下载能力 `GetMediaData`（根目录 `lib/tool_testSdk.cpp` type=2 证实），但 `SDKManager`（`sdk_wrapper.py`）只绑定了 `NewSdk/Init/GetChatData/DecryptData/Slice 系列/DestroySdk`，**`GetMediaData` 与 `MediaData_t` 结构体均未绑定**。

读取侧 / 展示侧现状（本 change 一并打通）：`/chat-records/messages` 读取端点（`endpoints/chat_record.py:list_messages`）从 `messages_json` 构造 `ChatMessageItem` 响应，但当前 schema 只有 `content`/`sdkfileid`，**没有 `image_url`/`file_record_id`**——即便 messages_json 里有也不透传；前端 `ChatRecordView`「发送内容」列对 image 消息只渲染 `row.content || '【图片】'`，无图片元素。本 change 把读取透传与前端展示纳入同一端到端闭环。

硬约束：
- 企微会话存档 `sdkfileid` 有 **~3 天有效期**，过期永久失效。
- `daily_chat_sync` 采集的是**昨天**数据（`yesterday = today - 1`），下载时还剩 ~2 天余量。
- 后端全异步架构，C-SDK 是同步阻塞调用，必须 `asyncio.to_thread` 隔离；macOS `.so` 不可用，`SDKManager.load()` 会优雅降级。
- `knowledge-import-via-cos`（**已归档**）落地的 `file_records` 资产台账（`ref_count` + 归零清理 `cleanup_if_zero`）、COS `download_bytes`/`delete_object` 已就位，本 change 复用之。

## Goals / Non-Goals

**Goals:**
- image 消息采集时同步下载二进制、存 COS、回填 `messages_json`。
- 复用 `file_records` 台账：跨天/跨群共享的图，最后一条消息引用消失才删 COS。
- 30 天清理 `chat_record_days` 行时联动释放底层 COS 存储。
- backfill 脚本验证下载链路 + 抢救上线前 ≤3 天空窗期图片。
- 后端读取端点透传 `image_url`/`file_record_id`，前端可获取。
- 前端 image 消息展示真实图片（缩略图 + 全屏预览），`image_url` 缺失优雅占位。

**Non-Goals:**
- OCR / 多模态图片理解（后续 change；本次仅存图 + 透传 `file_record_id` 为其预留）。
- `voice`/`video`/`file`/`emotion` 等其他媒体类型（本次仅 `image`）。
- 聊天记录视图重构为聊天气泡时间线（保持现有 `NDataTable` 表格）。
- 图片压缩 / 缩略图变体生成（COS 原图直读）。
- 预签名 URL、CDN、COS 生命周期规则。
- 历史（>3 天）已过期图片回溯——**企微硬限制，无法挽回**。

## Decisions

### 1. 方案 A：采集时同步下载（而非异步 job / 按需）

在 `daily_chat_sync` 内，解密出 image 消息后立即 `GetMediaData` 下载。

**Alternatives：**
- 异步补拉 job（采集只记 sdkfileid，另起高频 job 扫「无 file_record_id」的图）：多一层状态机；job 故障超 3 天则图片永久丢失。被否——复杂度换来的"采集快"对每日定时任务无价值。
- 按需下载（前端点开才下）：历史图片 sdkfileid 已过期，**根本下不到**。被否。

**理由**：采集本就是事后批处理，采的是昨天数据（sdkfileid 还剩 2 天保质期），方案 A 把"过期丢失"风险归零，代价仅是单次任务变慢——对每天跑一次的定时任务可接受。

### 2. 复用 `file_records` 台账 + `ref_count` 语义泛化

聊天图片纳入 `file_records`（`upload_source=2`、`business_module="chat-image"`），`ref_count` 语义从"Knowledge 行数"泛化为"业务引用活跃数"：知识库 +N/-1，聊天图片 +1/-N。采集时 `file_record_id` 回填进 `messages_json`，作为溯源与清理反查键。

**Alternatives**：只在 `messages_json` 存 `cos_key`，不纳入台账。被否——跨天/跨群共享的图（A 发、B 转发，或跨天出现）删第一处时要么误删 COS（其他引用 404）要么留孤儿对象。`ref_count` 天然解决"最后引用消失才删"。

### 3. 去重键用企微自带 `md5sum`

image 消息体已带 `md5sum`（企微算好），零成本且语义等同于 `file_records.file_md5`。同 `md5sum` → `find_by_md5` 命中 → 复用 `file_record` 与 COS 对象，仅 `ref_count +1`。`_format` 需扩展提取 `md5sum`/`filesize`（当前只提 `sdkfileid`）。

**Alternatives**：下载后自算 MD5。被否——下载前无法去重（必先下完整图才能算），且企微已给。

### 4. 图片命名 `{msgid}.jpg`

`msgid` 全局唯一，COS key 天然不撞；同 `md5sum` 复用时 `file_name` 保留首次（与 `knowledge-base` 复用语义一致）。

> 注：知识库导入存在"同名不同内容 COS key 覆盖"隐患（`_make_key` 不含 md5），属 `knowledge-import-via-cos` 范围，本 change 不处理；聊天图片因 `msgid` 命名对该隐患免疫。

### 5. 下载核心逻辑封装为可复用 service

`sync_chat_image(msg) → file_record_id`（下载→`md5sum` 去重→`upload_bytes`→登记/`+1` `file_record`→回填）封装为一个 service 函数，`daily_chat_sync` 主流程与 backfill 脚本**共用**，非两套逻辑。过期/失败 `try/except` 跳过，不中断采集。

### 6. 30 天清理走物理删 + 联动 `ref_count`

`scheduler` 新 job（复用 `deployment-backend-scheduler` 进程）每日扫 `collect_date < today-30` 的 `chat_record_days` 行：删前解析 `messages_json`，按 `file_record_id` 计数（同图多次引用算多次）联动 `ref_count -N`，归零触发 `cleanup_if_zero`（复用现成锁内双检 → 物理删 COS + 物理删 file_record）。`chat_record_days` 物理删与 `knowledge`/`file_record` 破例一致（`messages_json` 可能数 MB，逻辑删占空间）。

### 7. `GetMediaData` 绑定 + 512KB 分片

按企微 SDK 契约：每次拉取 ≤512KB，`MediaData.outindexbuf` 作下一片入参续传，`MediaData.is_finish=1` 判完，累积为完整 `bytes`。需新增 `MediaData_t` 结构体定义 + `NewMediaData`/`FreeMediaData` 绑定。同步 C 调用经 `asyncio.to_thread` 隔离（与 `decrypt_data`/`get_chat_data` 一致）。

### 8. 回填 `file_record_id`（主）+ `image_url`（派生）

`file_record_id` 是文件身份证——后续 OCR/多模态经 `download_bytes(file_record.file_key)` 拉成 bytes 喂模型，不依赖会过期的 URL。`image_url` 从 `file_record.file_key` 派生供前端展示。两者都存 `messages_json`，职责分离。

### 9. 后端读取端点纯字段透传，不新增端点

`ChatMessageItem` 加 `image_url`/`file_record_id` 两个 `Optional` 字段，`list_messages` 构造时 `m.get("image_url")`/`m.get("file_record_id")`。读取侧职责单一，不动 `messages_json` 写入结构、不新增端点。

**Alternatives**：新增 `/chat-records/messages-with-image` 端点。被否——旧端点加 `Optional` 字段向后兼容，双端点徒增维护负担。

### 10. 前端用 `NImage` + `NImageGroup`（Naive UI 原生）

「发送内容」列对 `msgtype === 'image' && image_url` 的消息用 `h(NImage, { src, objectFit: 'cover', width, height, previewEnabled: true })` 渲染缩略图；消息弹窗（`NModal`）模板层用 `NImageGroup` 包裹，同群图片预览态连续翻阅。

**Alternatives**：手写 `<img>` + 自定义 lightbox。被否——违反前端 `CLAUDE.md`「禁止造轮子」，`NImage` 原生自带 preview/zoom/group。

### 11. COS 原图直读做缩略，不生成缩略图变体

`NImage.src` 直接用 `image_url`（COS 原图），靠 `object-fit: cover` + 固定尺寸视觉缩略。本次 Non-Goal 不引入图片处理；聊天查看低频管理操作，单图通常 <1MB 可接受。未来按需引入 COS 数据万象缩略图参数（`?imageMogr2/...`），契约不变。

### 12. `file_record_id` 透传预留 OCR，前端本次不用于展示

后端透传 `file_record_id`，前端 TS 类型声明，但 `ChatRecordView` 本次只用 `image_url` 驱动展示。`file_record_id` 为后续 OCR / 多模态（`download_bytes` 喂模型）与资产溯源预留——与 Decision 8 的写入侧回填一脉相承，零额外成本。

### 13. 跨端 change 分组 apply：后端组先定契约，前端组后消费

OpenSpec change 跨端描述；apply 分「后端组」（SDK + 采集 + 透传 + 清理 + backfill）与「前端组」（类型 + `NImage` 渲染 + 测试）两组，**后端组先行定义 `ChatMessageItem` 契约，前端组再消费**，各自单端隔离提交、各自跑 pytest / vitest。遵守代码隔离红线。

## Risks / Trade-offs

| 风险 | 缓解 |
|------|------|
| `sdkfileid` 3 天过期，错过即永久丢失 | 方案 A 采集时立即下载；backfill 抢救 ≤3 天空窗期；>3 天历史图文档明示无法挽回 |
| macOS `.so` 不可用，`GetMediaData` 本地测不了 | backfill 脚本在 dev 库真实数据（≤3 天）上验证端到端；分片循环逻辑靠 mock `SDKManager` 单测 |
| 图片下载拖慢采集主流程 | 单图通常 <1MB、分片数少；单图失败 `try/except` 跳过不中断；必要时 `asyncio.sleep` 限频 |
| `file_records` 跨 change 维护耦合 | 复用 `knowledge-import-via-cos`（已归档）落地成果；本 change MODIFY 其 3 个 requirement（枚举/ref_count 语义/归零触发） |
| `messages_json` 膨胀 | 仅加两个字符串字段（`file_record_id`/`image_url`），二进制不进 JSON（在 COS） |
| 下载与采集事务边界 | 图片下载+COS 上传是网络 IO，在 DB 事务外执行；`ref_count +1` 与 `messages_json` 回填同事务 |
| `NImage` 在 `NDataTable` render 函数集成 | 用 `h(NImage, {...})` 与现有 `messageColumns` 的 `render(row)` 风格一致 |
| `NImageGroup` 跨行包裹与 `NDataTable` 配合 | group 包在 `NModal` 模板层，单元格只渲染 `NImage`，预览翻阅由 group 接管 |
| COS 原图大图列表流量 | 聊天查看为低频管理操作；未来按需引入 COS 数据万象缩略图参数（契约不变） |

## Migration Plan

1. **前置**：`knowledge-import-via-cos` 已归档（`file_records` 表 / `cleanup_if_zero` / `increment_ref` / COS `download_bytes`+`delete_object` 进入 `openspec/specs/`）。
2. **后端组**（顺序）：SDK 绑定 `GetMediaData` → 下载 service → `daily_chat_sync` 接入（回填）→ `ChatMessageItem` 透传字段 → 30 天清理 job → backfill 脚本。
3. **前端组**：TS 类型加字段 → `ChatRecordView` `NImage` + `NImageGroup` 渲染 → `tests/unit/` 单测 → `tests/e2e/` Playwright。
4. **无 DB 迁移**：`messages_json` 是 JSON 字段（加键无需迁移）；`upload_source` 是 int 字段（语义扩展无需迁移）。
5. **回滚**：后端字段 `Optional`，回退不影响旧消费方；前端回退到 `content` 占位逻辑；已上传 COS 的图片成孤儿对象，可后续清理脚本处理（同 `knowledge-import-via-cos` 策略，本次不自动）。

## Open Questions

- `file_records.uploader` 聊天图片填发送者 userid（溯源到具体人）还是固定 `"wecom-collector"`？——实现阶段定。
- 30 天清理 job 的执行时间（随 `daily_chat_sync` 之后，或独立凌晨档）与扫描批次大小——实现阶段定。
- `NImage` 缩略图固定尺寸（`80×80` / `60×60`？）——实现阶段定，参照 `NDataTable size="small"` 行高。
- `NImageGroup` 包裹范围（整个 `NModal` 跨行翻阅 vs 每行独立）——倾向整个 `NModal`（同群连续翻阅体验好），实现阶段验证 `NDataTable` render 函数内 `NImage` 能否被外层 group 接管。
