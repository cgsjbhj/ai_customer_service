# file-record Specification

## Purpose
文件资产登记与生命周期管理能力。以 `file_records` 表登记上传至 COS 的文件资产，通过 `file_md5` 内容寻址去重、`ref_count` 引用计数追踪活跃业务引用（知识库 Knowledge 行与聊天图片消息），引用归零后物理清理 COS 对象与记录，并由 scheduler 定时兜底重试清理。

## Requirements
### Requirement: file_records 文件资产表

系统 SHALL 提供 `file_records` 表，每行记录一个被上传的文件资产，至少包含以下字段：`id`（主键）、`uploader`（上传人）、`file_name`（原始文件名）、`file_size_kb`（文件大小，整数，单位 KB）、`file_md5`（文件级 MD5）、`ref_count`（活跃引用数，整数，默认 0）、`file_key`（COS 对象 Key）、`download_url`（COS 访问地址）、`upload_source`（上传来源，整数枚举）、`upload_status`（上传状态，整数枚举）、`file_type`（文件类型，如 txt/csv/xlsx）、`business_module`（业务模块名）、`pending_delete_at`（待清理标记时间，可空）、`is_deleted`（继承 Base，保留但本次不使用）、`created_at`、`updated_at`。表 SHALL 带 `CHECK (ref_count >= 0)` 约束。**删除走物理删除**（`DELETE` 行）——经用户批准破例不遵循项目「所有模型逻辑删除」红线；`is_deleted` 恒为 0，`ActiveQuery` 过滤在此表为 no-op。

#### Scenario: 首次登记新文件

- **WHEN** 一个未登记过的文件（新 md5）被上传登记
- **THEN** 系统在 `file_records` 插入一行，`ref_count = 0`，`is_deleted = 0`，`pending_delete_at` 为 NULL
- **AND** `file_size_kb` 为文件字节数折算的 KB 值，`file_key` / `download_url` 为 COS 对象地址

#### Scenario: ref_count 不允许为负

- **WHEN** 任何更新使 `ref_count` 趋于负值
- **THEN** `CHECK (ref_count >= 0)` 约束抛错，事务回滚

### Requirement: upload_source 与 upload_status 枚举

`upload_source` SHALL 取值：`1=知识库导入`、`2=聊天图片采集`（后续业务扩展新增来源）。`upload_status` SHALL 取值三态：`1=未上传`、`2=上传中`、`3=已上传`。知识库导入与聊天图片采集均为同步上传，SHALL 只产生 `upload_status=3（已上传）`；`未上传/上传中` 为未来分片上传预留。

#### Scenario: 知识库导入登记来源与状态

- **WHEN** 通过知识库导入端点登记一个文件
- **THEN** 该 file_record 的 `upload_source = 1`，`upload_status = 3`

#### Scenario: 聊天图片采集登记来源与状态

- **WHEN** `daily_chat_sync` 采集时下载一张图片并首次登记
- **THEN** 该 file_record 的 `upload_source = 2`，`business_module = "chat-image"`，`upload_status = 3`

### Requirement: file_md5 内容寻址去重

系统 SHALL 以 `file_md5` 为去重键，通过 Redis 分布式锁 `lock:file_md5:{md5}`（TTL 180 秒）串行化同 md5 的并发上传。锁内查询 `file_records`（经 `ActiveQuery` 过滤逻辑删除）：命中则复用既有 `file_key` 与 `file_record_id`，不重新上传 COS；未命中则上传 COS 并 INSERT 新记录。系统 SHALL NOT 对 `file_md5` 加唯一索引。复用时 `file_name` SHALL 保留首次登记的值。

#### Scenario: 并发上传同 md5 文件只产生一份 COS 对象与一条记录

- **GIVEN** 两个请求并发上传内容完全相同的文件（同 md5）
- **WHEN** 两请求抢 `lock:file_md5:{md5}`
- **THEN** 仅一个请求上传 COS 并 INSERT file_record，另一请求复用既有记录
- **AND** `file_records` 中该 md5 仅一条活跃记录，COS 中仅一份对象

#### Scenario: 同名文件不同内容产生独立记录

- **WHEN** 上传两个文件名相同（如 `faq.txt`）但内容不同的文件
- **THEN** 因 md5 不同，系统登记两条独立 file_record（同名但不同 id），各自上传独立 COS 对象

#### Scenario: 不同文件名相同内容复用同一记录

- **GIVEN** `faq.txt` 已登记，再上传内容完全相同的 `知识库.txt`（同 md5）
- **WHEN** 锁内查询命中既有记录
- **THEN** 系统复用既有 `file_key` 与 `file_record_id`，不重新上传 COS
- **AND** `file_name` 保持首次的 `faq.txt`，不更新为 `知识库.txt`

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

### Requirement: scheduler 兜底清理

系统 SHALL 在 `deployment-backend-scheduler` 进程中提供定时任务，扫描 `pending_delete_at IS NOT NULL` 且超过超时阈值仍未清理的 file_record，抢 `lock:file_md5:{md5}` 双检后重试 `delete_object`；成功则物理删除 file_record 并清空 `pending_delete_at`。

#### Scenario: 标记超时的记录被重试清理

- **GIVEN** 一条 file_record `pending_delete_at` 已超过超时阈值，COS 对象仍存在
- **WHEN** scheduler 定时任务扫描到该记录
- **THEN** 抢锁双检后重试 `delete_object`
- **AND** 成功后物理删除 file_record 并将 `pending_delete_at` 置 NULL
