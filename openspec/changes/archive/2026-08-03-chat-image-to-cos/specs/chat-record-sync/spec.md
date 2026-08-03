## ADDED Requirements

### Requirement: 采集时下载 image 消息图片并登记文件资产

`daily_chat_sync` 采集链路 SHALL 对每条通过过滤的 image 消息，在持久化到 `chat_record_days.messages_json` 之前完成图片二进制获取与 COS 上传：以消息的 `sdkfileid` 经企微 C-SDK `GetMediaData`（`SDKManager` 封装，512KB 分片累积为完整 `bytes`）下载图片；以企微 `md5sum` 为去重键查 `file_records`——命中则复用既有 `file_key` 与 `file_record_id` 且 `ref_count += 1`，未命中则 `upload_bytes` 上传 COS 并新建 `file_record`（`ref_count=1`、`upload_source=2`、`business_module="chat-image"`、`upload_status=3`）。下载与上传成功后，SHALL 将 `file_record_id` 与 `image_url`（从 `file_record.file_key` 派生）回填到该消息在 `messages_json` 的对应项。单张图片下载/上传失败或 `sdkfileid` 过期 SHALL 不中断采集主流程，跳过该图且其消息项不回填文件字段。

#### Scenario: 首次出现的图片下载并回填

- **WHEN** `daily_chat_sync` 处理一条 image 消息，其 `md5sum` 在 `file_records` 中无活跃记录
- **THEN** 系统按 `sdkfileid` 下载图片 bytes、上传 COS、新建 `file_record`（`ref_count=1`、`upload_source=2`、`business_module="chat-image"`）
- **AND** 该消息项回填 `file_record_id` 与 `image_url`

#### Scenario: 同 md5sum 图片复用 COS 对象并累加引用

- **GIVEN** `file_records` 已存在 `md5sum=M` 的活跃记录（`ref_count=1`）
- **WHEN** 另一条 image 消息（转发，同 `md5sum=M`）被采集
- **THEN** 系统 `find_by_md5(M)` 命中，不重新上传 COS，`ref_count` 更新为 2
- **AND** 该消息项回填复用的 `file_record_id`

#### Scenario: sdkfileid 过期或下载失败不中断采集

- **WHEN** 一条 image 消息的 `sdkfileid` 已过期（距今 >3 天）或 `GetMediaData` 抛错
- **THEN** 系统跳过该图，不回填文件字段
- **AND** 采集任务继续处理其余消息，不因该图异常终止

#### Scenario: 图片下载与 COS 上传在 DB 事务外执行

- **WHEN** 处理一条 image 消息
- **THEN** `GetMediaData` 下载与 `upload_bytes` 上传（网络 IO）在 `messages_json` 回填的 DB 事务之外执行
- **AND** `ref_count += 1` 与 `messages_json` 回填在同一个 DB 事务内提交

### Requirement: chat_record_days 过期清理与文件资产联动

系统 SHALL 在 `deployment-backend-scheduler` 提供定时清理 job，扫描 `collect_date < today - 30` 的 `chat_record_days` 行并**物理删除**（`DELETE` 行，不走逻辑删）。删除前 SHALL 解析该行 `messages_json`，收集所有 image 消息项的 `file_record_id` 并按出现次数计数；在物理删 `chat_record_days` 行的同一 DB 事务内，对每个 `file_record_id` 按其在行内的引用次数 `ref_count -= N`（`RETURNING` 取新值）。事务 commit 后，对 `ref_count <= 0` 的 `file_record` 触发归零清理（复用 `cleanup_if_zero`：抢 `lock:file_md5:{md5}` 锁内双检 → 物理删 COS + 物理删 file_record）。

#### Scenario: 删除含图片的过期行联动递减并归零清理

- **GIVEN** 某 `chat_record_days` 行 `collect_date` 超过 30 天，其 `messages_json` 含 2 条 image 消息引用同一个 `file_record_id=42`（`ref_count=2`，无其他引用）
- **WHEN** 清理 job 处理该行
- **THEN** 同事务物理删该 `chat_record_days` 行，`file_record_id=42` 的 `ref_count` 递减 2 至 0
- **AND** 事务 commit 后归零清理物理删 COS 对象与 `file_record` 行

#### Scenario: 跨行共享图片删一行后仍保留 COS

- **GIVEN** `file_record_id=42` 被 D1（已过期）与 D2（未过期）两行各引用一次，`ref_count=2`
- **WHEN** 清理 job 删除 D1，联动 `ref_count -= 1` 至 1
- **THEN** `ref_count` 为 1（>0），不触发归零清理，COS 对象与 file_record 保留供 D2 引用

#### Scenario: 无图片引用的过期行直接物理删除

- **WHEN** 某 `chat_record_days` 行 `collect_date` 超过 30 天，`messages_json` 中无 image 消息
- **THEN** 系统直接物理删该行，不触发任何 `file_record` 联动

#### Scenario: 过期行物理删除而非逻辑删除

- **WHEN** 清理 job 删除 `collect_date < today - 30` 的 `chat_record_days` 行
- **THEN** 行被 `DELETE` 物理移除，不设 `is_deleted=1`

### Requirement: 消息查询响应透传图片资产字段

`GET /chat-records/messages` 读取端点返回的每条 `ChatMessageItem` SHALL 包含 `image_url` 与 `file_record_id` 两个可选字段，其值由该消息在 `messages_json` 对应项透传而来：`image_url` 为图片的可访问 URL（由 `file_record.file_key` 派生），`file_record_id` 为文件资产台账 id。两个字段 SHALL 声明为 `Optional`——对历史消息、或采集时 `sdkfileid` 过期未下到图的消息，SHALL 返回 `None`。本透传 SHALL NOT 新增 REST 端点、SHALL NOT 改动 `messages_json` 的写入结构、SHALL NOT 产生数据库迁移。

#### Scenario: image 消息透传 image_url 与 file_record_id

- **GIVEN** 某 image 消息的 `messages_json` 项已含 `image_url="https://cos.../msgid.jpg"` 与 `file_record_id=42`（由采集链路回填）
- **WHEN** 前端调用 `GET /chat-records/messages` 拉取该群当日消息
- **THEN** 响应中该条 `ChatMessageItem.image_url` 等于该 URL，`file_record_id` 等于 42

#### Scenario: 历史无图消息两字段为 None

- **GIVEN** 某 image 消息采集时 `sdkfileid` 已过期，`messages_json` 项不含 `image_url` / `file_record_id`
- **WHEN** 前端拉取该消息
- **THEN** 响应 `ChatMessageItem.image_url = None` 且 `file_record_id = None`
- **AND** 端点不抛错，正常返回该消息其余字段

#### Scenario: text 消息图片字段为 None

- **WHEN** 响应一条 `msgtype='text'` 消息
- **THEN** 其 `image_url` 与 `file_record_id` 均为 `None`

#### Scenario: 透传不新增端点与迁移

- **WHEN** 本 requirement 落地
- **THEN** 仅扩展 `ChatMessageItem` schema 字段与 `list_messages` 的构造逻辑
- **AND** 不新增 REST 端点，不产生 alembic 迁移文件
