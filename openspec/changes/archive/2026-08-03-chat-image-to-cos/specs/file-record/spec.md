## MODIFIED Requirements

### Requirement: upload_source 与 upload_status 枚举

`upload_source` SHALL 取值：`1=知识库导入`、`2=聊天图片采集`（后续业务扩展新增来源）。`upload_status` SHALL 取值三态：`1=未上传`、`2=上传中`、`3=已上传`。知识库导入与聊天图片采集均为同步上传，SHALL 只产生 `upload_status=3（已上传）`；`未上传/上传中` 为未来分片上传预留。

#### Scenario: 知识库导入登记来源与状态

- **WHEN** 通过知识库导入端点登记一个文件
- **THEN** 该 file_record 的 `upload_source = 1`，`upload_status = 3`

#### Scenario: 聊天图片采集登记来源与状态

- **WHEN** `daily_chat_sync` 采集时下载一张图片并首次登记
- **THEN** 该 file_record 的 `upload_source = 2`，`business_module = "chat-image"`，`upload_status = 3`

### Requirement: ref_count 活跃引用数语义

`ref_count` SHALL 表示该 file_record 当前被业务实体引用的活跃次数，具体语义因 `upload_source` 而异：

- **知识库导入（`upload_source=1`）**：关联的、未删除的 Knowledge 行数。导入产生 N 条新 Knowledge 时同事务 `ref_count += N`；删除一条 Knowledge 时同事务 `ref_count -= 1`（`RETURNING` 取新值）。二次上传若因文本级 `content_md5` 去重未新增 Knowledge，`ref_count` 不变。
- **聊天图片采集（`upload_source=2`）**：引用该图的消息条数。采集一条 image 消息（无论是否复用 COS 对象）时同事务 `ref_count += 1`；删除 `chat_record_days` 行时按该行 `messages_json` 中该图的引用次数 `ref_count -= N`。

`ref_count` SHALL NOT 因同 md5 命中复用而重复上传 COS 对象。

#### Scenario: 导入产生新知识累加 ref_count

- **GIVEN** 某 file_record 当前 `ref_count = 0`
- **WHEN** 消费者解析该文件并实际新增 5 条 Knowledge（文本去重后）
- **THEN** 同事务将 `ref_count` 更新为 5

#### Scenario: 二次上传因文本去重无新增不改变 ref_count

- **GIVEN** 某 file_record 的内容已被导入，5 条 Knowledge 均在库
- **WHEN** 同 md5 文件再次上传并触发解析
- **THEN** 因文本级 `content_md5` 全部命中去重，实际新增 0 条 Knowledge
- **AND** `ref_count` 保持原值不变

#### Scenario: 删除一条知识递减 ref_count

- **GIVEN** 某 file_record `ref_count = 5`
- **WHEN** 删除一条引用该文件的 Knowledge
- **THEN** 同事务 `ref_count` 更新为 4

#### Scenario: 采集聊天图片累加 ref_count

- **GIVEN** 一张 `md5sum=M` 的图片首次被采集，已新建 `file_record`（`ref_count=1`）
- **WHEN** 另一条同 `md5sum=M` 的 image 消息（转发）被采集
- **THEN** 系统复用 COS 对象，同事务 `ref_count` 更新为 2

#### Scenario: 删除 chat_record_days 行按引用次数递减

- **GIVEN** 某 file_record `ref_count = 3`，被一个即将删除的 `chat_record_days` 行引用 2 次
- **WHEN** 清理 job 删除该行
- **THEN** 同事务 `ref_count` 递减 2 至 1

### Requirement: ref_count 归零清理

当任何业务删除使 `ref_count` 减至 `<= 0` 时——无论是删除 Knowledge，还是删除 `chat_record_days` 行联动递减——系统 SHALL 在 DB 事务之外执行归零清理：抢 `lock:file_md5:{md5}` 锁，**双检**（再次 SELECT `ref_count`）确认仍 `<= 0` 后，物理删除 COS 对象（`delete_object`）并物理删除 file_record（`DELETE` 行）。双检发现已被并发复用（`ref_count > 0`）SHALL 放弃清理。COS 删除失败 SHALL 将该 file_record 的 `pending_delete_at` 置为当前时间，等待重试。

#### Scenario: 删除最后一条知识引用触发清理

- **GIVEN** 某 file_record 仅剩 1 条活跃 Knowledge 引用（`ref_count = 1`）
- **WHEN** 该条知识被删除，`ref_count` 减至 0
- **THEN** 系统抢 `lock:file_md5:{md5}` 后双检确认仍为 0
- **AND** 物理删除 COS 对象，物理删除 file_record（`DELETE` 行）

#### Scenario: 删除最后一条聊天图片引用触发清理

- **GIVEN** 某 file_record 仅剩一个 `chat_record_days` 行引用（`ref_count = 1`）
- **WHEN** 清理 job 删除该行使 `ref_count` 减至 0
- **THEN** 系统抢锁后双检确认仍为 0，物理删除 COS 对象与 file_record

#### Scenario: 双检发现已被复用则放弃清理

- **GIVEN** `ref_count` 减至 0 触发清理流程
- **WHEN** 抢锁后双检发现 `ref_count` 已被并发复用回升至 > 0
- **THEN** 系统不删除 COS 对象，保留 file_record 活跃

#### Scenario: COS 删除失败标记待清理

- **GIVEN** 归零清理进入 `delete_object` 阶段
- **WHEN** COS 删除抛出网络/服务异常
- **THEN** file_record 的 `pending_delete_at` 被置为当前时间
- **AND** file_record 行保留（pending 状态），等待 scheduler 重试
