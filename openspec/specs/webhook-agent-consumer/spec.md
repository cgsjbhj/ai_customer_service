# webhook-agent-consumer Specification

## Purpose
消费者从 `webhook_task_stream` 消费 JSON 格式的 webhook 任务，调用 Agent 生成回复后通过适配器回发到外部系统，并将消息写入 PG。

## Requirements
### Requirement: 消费 Webhook 任务
`WebhookAgentConsumer` SHALL 从 `webhook_task_stream` 消费 JSON 格式的 webhook 任务。解包后 SHALL 加载同 session_id 既有会话的已回答问答对构建 history（无锁读、不阻塞并发写入；会话不存在时 history 为空列表），再调用 `call_agent()` 生成 LLM 回复——同会话内连续追问 SHALL 具备上下文连续性。

#### Scenario: 消费文本消息任务
- **WHEN** 消费者从 `webhook_task_stream` 消费到文本消息任务
- **THEN** 解包 JSON 获取 session_id、agent_id、user_id、content 等字段
- **AND** 调用 `call_agent(agent_id, session_id, user_id, history, content)` 生成回复

#### Scenario: 既有会话携带上下文
- **WHEN** 会话已有包含回答的历史问答对，消费者处理该会话的下一条消息
- **THEN** `call_agent` 收到的 history 包含全部已回答问答对（question/answer）
- **AND** LLM 回复能感知本轮之前的提问与回答

#### Scenario: 新会话无上下文
- **WHEN** session_id 对应会话尚不存在（或历史问答对均无回答）
- **THEN** 传给 `call_agent` 的 history 为空列表，回复仅基于当前提问

### Requirement: Agent 回复通过适配器回发
消费者 SHALL 在调用 LLM 前完成 robotKey 的适配器配置解析：解析失败时 SHALL 记录 warning 日志并按永久失败丢弃（MUST NOT 调用 LLM）。回复成功落库后，消费者 SHALL 调用适配器将回复发回外部系统。回发调用返回业务失败（HTTP 成功但业务码非成功）时，SHALL 记录 error 日志，消息按成功终态确认（已落库数据保留，MUST NOT 重试、MUST NOT 回滚落库）。

回发完成后（回发成功与回发业务失败两条路径均 SHALL 覆盖），消费者 SHALL 刷新该任务 conversationId 对应的会话映射 TTL（重置为 600 秒）：刷新仅对现存映射续期，映射已过期时 MUST NOT 重建；刷新发生异常时 SHALL 仅记录日志，MUST NOT 影响消息终态（MUST NOT 因此重试——落库与回发已完成，重试会导致重复落库重复回发）。回发阶段抛出异常（走永久失败丢弃）时无需刷新。

#### Scenario: send_source=1 使用有机云适配器
- **WHEN** 任务中 `send_source=1`
- **THEN** 获取 `YJYAdapter` 实例，调用 `send_message()` 发送 Agent 回复到有机云

#### Scenario: robotKey 解析失败前置丢弃
- **WHEN** 任务中 robotKey 解析不到适配器配置
- **THEN** 记录 warning 日志，标记消息为永久失败（DROP）
- **AND** 不调用 LLM、不落库、不回发

#### Scenario: 回发业务失败但已落库
- **WHEN** 回发调用返回业务失败（HTTP 成功但业务码非成功，如 token 无效）
- **THEN** 记录 error 日志，消息按成功终态确认
- **AND** 已落库的问答记录保留，不重试、不回滚

#### Scenario: 回发成功后刷新会话映射 TTL
- **WHEN** 适配器回发成功
- **THEN** 该 conversationId 的会话映射 TTL 重置为 600 秒
- **AND** 消息按成功终态确认

#### Scenario: 回发业务失败仍刷新会话映射 TTL
- **WHEN** 回发返回业务失败（消息按成功终态确认）
- **THEN** 该 conversationId 的会话映射 TTL 仍重置为 600 秒（回复已落库，用户可能追问）

#### Scenario: 刷新时映射已过期不重建
- **WHEN** 消费者执行 TTL 刷新时该 conversationId 的映射已过期不存在
- **THEN** 不重建映射，仅记录结果日志

#### Scenario: 刷新异常不影响消费终态
- **WHEN** TTL 刷新调用抛出异常（如 Redis 不可用）
- **THEN** 仅记录 error 日志，消息仍按成功终态确认
- **AND** MUST NOT 触发消息重试（避免重复落库重复回发）

### Requirement: 文本回复写入 PG
消费者 SHALL 将 Agent 回复写入 `Conversation` 表的 `messages_json`。若 session_id 对应的会话不存在，SHALL 自动创建新会话（title 取自 content 前 10 字）。`conversations.user_id` 列 SHALL 为字符串类型：webhook 模式 SHALL 写入外部会话 ID（`conversation_id`）原值（如 `R:10742606173158961`，群会话维度归属）；JWT 模式 SHALL 写入 `str(users.id)`。落库值由消费者从任务的 `conversation_id` 字段决定，MUST NOT 使用任务载荷的 `user_id`（senderId）。

落库 SHALL 先于向外部系统回发：消费者 SHALL 在 Agent 回复成功持久化之后才调用适配器回发。落库或回发阶段发生异常时，消费者 SHALL 按永久失败处理（丢弃当前消息并记录 error 日志），MUST NOT 将消息留待重试（本消费者全路径不产生 RETRY/PEL 滞留）。

消费者 SHALL 丢弃回声任务：任务的 `message_id` 以 `gm-` 为前缀（本系统机器人发出消息的回推）时，SHALL 记录 warning 后直接完成（不调用 LLM、不回发、不落库）。

#### Scenario: 已有会话追加消息
- **WHEN** session_id 对应的 Conversation 已存在
- **THEN** 在 `messages_json` 追加新的消息对（question/answer），更新 updated_at

#### Scenario: 新会话自动创建
- **WHEN** session_id 对应的 Conversation 不存在
- **THEN** 创建新 Conversation 记录（title=content[:10]），user_id 写入 conversation_id 原值，追加首条消息对

#### Scenario: 外部会话 ID 字符串落库
- **WHEN** webhook 任务的 conversation_id 为 `R:10742606173158961` 且载荷 user_id 为 64 位 senderId
- **THEN** 会话 user_id 落库为 `R:10742606173158961`，不使用载荷 user_id，不产生数值溢出

#### Scenario: 落库失败不回发
- **WHEN** Agent 回复生成后、写入 PG 阶段抛出异常
- **THEN** 消息按永久失败丢弃并记录 error 日志
- **AND** 不向外部系统回发该回复
- **AND** 消息不滞留待重试队列（PEL）

#### Scenario: 落库成功后回发
- **WHEN** Agent 回复已成功写入 PG
- **THEN** 消费者调用适配器将回复回发到外部系统

#### Scenario: 回声任务丢弃
- **WHEN** 任务 message_id 以 `gm-` 为前缀（机器人自身消息被有机云回推）
- **THEN** 记录 warning 日志后直接正常完成
- **AND** 不调用 LLM、不回发、不落库

### Requirement: 图片消息 COS 上传与登记（MD5 去重优先）
消费者处理 contentType=7 图片消息时，SHALL 执行以下流程：1) HTTP 下载 pic URL 的图片字节；2) 计算字节的 MD5；3) 查询 file_records 表按 MD5 去重——若已存在则跳过 COS 上传直接复用（ref_count+1），若不存在则上传 COS 并新建 file_record。最终写入 PG 的 `messages_json` 中的 image_url 为 COS 下载地址。

#### Scenario: 新图片（MD5 未命中）下载→上传→登记
- **WHEN** HTTP 下载图片成功，计算 MD5，在 file_records 中未找到同 MD5 记录
- **THEN** `COSFileUploader.upload_bytes()` 上传到 COS（module_name="webhook-image", file_md5=计算值）
- **AND** 创建 file_record（ref_count=1, upload_source=3, business_module="webhook-image"）
- **AND** PG 消息记录中 image_url 为 COS 下载地址

#### Scenario: 重复图片（MD5 命中）仅下载不复上传
- **WHEN** HTTP 下载图片成功，计算 MD5，在 file_records 中已存在同 MD5 记录
- **THEN** 跳过 COS 上传，对既有 file_record 执行 ref_count+1
- **AND** PG 消息记录中 image_url 复用已有 COS 下载地址（不产生新 COS 对象）

#### Scenario: 图片下载失败
- **WHEN** HTTP 下载 pic URL 失败（网络错误或非 2xx）
- **THEN** 记录 ERROR 日志（含 pic URL），跳过该消息，不写入 PG

### Requirement: webhook 会话并发写入安全
消费者并发落库同一会话时 SHALL 保证不丢回复、不丢消息：已存在会话的追加 SHALL 以行锁（SELECT ... FOR UPDATE）串行化，防止 `messages_json` 读-改-写丢失更新；并发首条消息创建会话撞 `session_id` 唯一约束时，SHALL 回退为重查该会话并追加本条消息对（MUST NOT 因唯一约束冲突按永久失败丢弃——该场景 LLM 已调用完成，DROP 后消息被 XDEL 永不重投，用户将永远收不到回复）。

#### Scenario: 并发首条消息不丢回复
- **WHEN** 同一群（同 session_id）的两条消息并发消费且会话行尚不存在
- **THEN** 后插入方撞唯一约束后重查会话并追加本条消息对，两条消息对全部落库、两条回复均送达

#### Scenario: 并发追加不丢更新
- **WHEN** 同一会话行的消息对被多个消费者并发追加
- **THEN** 行锁串行化追加，每条消息对均保留，question_seq_id 单调不重复
