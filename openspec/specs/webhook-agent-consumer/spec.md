# webhook-agent-consumer Specification

## Purpose
消费者从 `webhook_task_stream` 消费 JSON 格式的 webhook 任务，调用 Agent 生成回复后通过适配器回发到外部系统，并将消息写入 PG。

## Requirements
### Requirement: 消费 Webhook 任务
`WebhookAgentConsumer` SHALL 从 `webhook_task_stream` 消费 JSON 格式的 webhook 任务。解包后 SHALL 调用 `call_agent()` 生成 LLM 回复。

#### Scenario: 消费文本消息任务
- **WHEN** 消费者从 `webhook_task_stream` 消费到文本消息任务
- **THEN** 解包 JSON 获取 session_id、agent_id、user_id、content 等字段
- **AND** 调用 `call_agent(agent_id, session_id, user_id, history, content)` 生成回复

### Requirement: Agent 回复通过适配器回发
`call_agent()` 返回结果后，消费者 SHALL 根据 `send_source` 选择对应适配器，调用 `adapter.send_message()` 将回复发回外部系统。

#### Scenario: send_source=1 使用有机云适配器
- **WHEN** 任务中 `send_source=1`
- **THEN** 获取 `YJYAdapter` 实例，调用 `send_message()` 发送 Agent 回复到有机云

#### Scenario: send_source 未匹配到适配器
- **WHEN** 任务中 `send_source` 无对应适配器实现
- **THEN** 记录 ERROR 日志，标记消息为永久失败（DROP）

### Requirement: 文本回复写入 PG
消费者 SHALL 将 Agent 回复写入 `Conversation` 表的 `messages_json`。若 session_id 对应的会话不存在，SHALL 自动创建新会话（title 取自 content 前 10 字）。user_id 由上游 webhook 端点匹配 WecomExternalUser 后传入。

#### Scenario: 已有会话追加消息
- **WHEN** session_id 对应的 Conversation 已存在
- **THEN** 在 `messages_json` 追加新的消息对（question/answer），更新 updated_at

#### Scenario: 新会话自动创建
- **WHEN** session_id 对应的 Conversation 不存在
- **THEN** 创建新 Conversation 记录（title=content[:10]），追加首条消息对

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
