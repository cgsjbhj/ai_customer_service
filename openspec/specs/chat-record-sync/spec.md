# chat-record-sync Specification

## Purpose
企微群聊聊天记录每日采集链路（`scheduler/chat_sync`）的能力契约：从 SDK 增量拉取 → 解密 → 群成员验证 → 按天+群维度持久化，并为每条落库消息标记发送者类型（`sender_type` 整数 1/2/3/4 + `from` 用户名称，由外部用户主数据表驱动）；对 image 消息在持久化前下载图片并登记为 COS 文件资产、回填 `image_url`/`file_record_id`；由 scheduler 定时物理清理过期 `chat_record_days` 行并联动递减文件引用；读取端将图片资产字段透传给前端。

## Requirements

### Requirement: 全量群聊消息采集

`daily_chat_sync` 采集链路 SHALL 采集存档范围内**所有群聊**的 text/image 消息,不再以"客户群 / 包含机器人 `maiyun`"作为拉取门槛。单聊(1对1)消息(解密后 `roomid` 为空)SHALL 继续被排除。群名与成员信息**尽力而为**:能通过群详情接口获取的(客户群)正常回填 `room_name` 与发送者信息;无法获取的(非客户群、内部群、已解散、跨企业)消息仍须落库,`room_name` 为空、发送者按降级规则标记。

#### Scenario: 非客户群消息被采集而非丢弃

- **WHEN** 一条群聊 text/image 消息的 roomid 无法通过群详情接口验证(如企微返回 90501"该群不是客户群")
- **THEN** 该消息仍被采集并落库
- **AND** 该消息 `room_name` 为空、`sender_type` 为 `4`(未知)

#### Scenario: 单聊消息仍被排除

- **WHEN** 一条解密后的消息 `roomid` 为空(单聊)
- **THEN** 该消息被丢弃,不进入 `messages_json`

#### Scenario: 群验证失败不再阻断群内其他消息

- **WHEN** `get_group_detail` 对某 roomid 返回失败(非客户群 / 已解散 / 跨企业)
- **THEN** 该群消息仍被采集,群验证结果仅用于群名/成员补录,不用于消息过滤

#### Scenario: 成员同步跳过非客户群

- **WHEN** 全量成员同步遍历已知群时遇到群详情获取失败的群
- **THEN** 该群被跳过,不写入 `wecom_external_users`,不影响其他群同步

#### Scenario: 补录对非客户群不重复调用失败接口

- **WHEN** 发送者补录遇到本批次内已确认无法获取群详情的 roomid
- **THEN** 该群不再重复调用群详情接口,其未命中发送者直接按降级规则归为 `4`(未知)

#### Scenario: 明文 JSON 含未转义控制字符仍被采集

- **WHEN** C-SDK `DecryptData` 返回成功(`ret=0`),但其明文 JSON 字符串值内含未转义的裸控制字符(如用户多行文本正文内嵌真实换行 `\n`=0x0A、制表符 `\t`=0x09)
- **THEN** 该消息被成功解析并采集,不抛 `json.decoder.JSONDecodeError`、不进入异常分支、不被丢弃
- **AND** 消息正文中的真实换行等控制字符原样保留,随 `messages_json` 透传落库
- **AND** 采集任务继续处理其余消息

### Requirement: 群聊消息发送者类型标记

`scheduler/chat_sync` 采集链路 SHALL 在每条落库的群聊消息对象中写入 `sender_type` 字段,取值为**整数枚举** `1`(机器人)、`2`(员工)、`3`(客户)、`4`(未知人员)。`sender_type` 的判定由**企微外部用户主数据表**(`wecom_external_users`)驱动,不再使用单纯的 `_target_userid` 二分字符串判定。

消息体结构 MUST 包含:

- `from_user`:保留原始企微 userid(不覆盖)
- `from`:用户名称(来自外部用户表 `name`;未命中且补录失败时保留 userid 原值)
- `sender_type`:整数 1/2/3/4

`sender_type` 判定规则(在 `ChatFetcher._group_by_date` 中、对 `MessageDecryptor._format()` 的输出补充该字段时执行):

1. **机器人优先**:`from_user == _target_userid`(环境变量 `WEWORK_TARGET_USERID`,默认 `maiyun`) → `sender_type = 1`,`from` = 表中该 userid 的 `name`(若有记录)或 `_target_userid` 原值
2. **查表命中**:`from_user` 在 `wecom_external_users` 表中存在记录 → `sender_type` = 记录的 `user_type`,`from` = 记录的 `name`
3. **未命中**:表里无记录 → 触发整群补录(按 `roomid` 调 `get_group_detail`,整群未入库成员批量 INSERT),补录后回填本条消息;补录失败(API 异常、群为非客户群无法获取详情、或 `from_user` 不在群成员列表) → `sender_type = 4`,`from` 保留 userid 原值

企微 member.type → user_type 映射(补录入库时):member.type=1(企业成员)→ 2(员工),member.type=2(外部联系人)→ 3(客户),其他/缺失 → 4(未知)。

`sender_type` 与 `from` 写入消息级 JSON 对象,随 `chat_record_days.messages_json` 数组透传落库;不新增表列、不做 `chat_record_days` 数据库迁移。本要求不提供任何读取侧兼容逻辑(历史已落库消息的 `sender_type` 仍是旧字符串 `"bot"|"user"`,由下游消费方自行兼容 `int|str` 两种取值)。

#### Scenario: 机器人账号发出的消息标记为 1

- **WHEN** 一条解密后的群聊消息 `from_user == "maiyun"`(即等于 `WEWORK_TARGET_USERID`)
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为整数 `1`
- **AND** `from_user` 仍为 `"maiyun"`,`from` 为机器人名称(表中有记录时)或 `"maiyun"`(无记录时)

#### Scenario: 员工账号发出的消息标记为 2

- **WHEN** 一条解密后的群聊消息 `from_user == "lutao"`,且外部用户表中该 userid 记录 `user_type=2`(员工)、`name="陆涛"`
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为整数 `2`,`from` 为 `"陆涛"`

#### Scenario: 客户账号发出的消息标记为 3

- **WHEN** 一条解密后的群聊消息 `from_user == "wm1_xxx"`,且外部用户表中该 userid 记录 `user_type=3`(客户)、`name="广东兴邦"`
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为整数 `3`,`from` 为 `"广东兴邦"`

#### Scenario: 未命中表时整群补录后回填

- **WHEN** 一条消息 `from_user == "new_user"`,表里无记录,其所属 roomid 调 `get_group_detail` 成功且 `member_list` 含该 userid(member.type=2)
- **THEN** 整群未入库成员批量 INSERT,该 userid 入库 `user_type=3`
- **AND** 本条消息 `sender_type` 为 `3`,`from` 为成员 `name`

#### Scenario: 补录失败或退群用户保守归为 4

- **WHEN** 一条消息 `from_user == "gone"`,表里无记录,且 `get_group_detail` 异常(含非客户群无法获取详情)或 `member_list` 中找不到该 userid
- **THEN** 本条消息 `sender_type` 为整数 `4`,`from` 保留原始 userid `"gone"`
- **AND** 采集任务不因此中断,继续处理其他消息

#### Scenario: 发送人为空时归为 4

- **WHEN** 一条解密后的群聊消息 `from_user` 为空字符串或缺失
- **THEN** 该消息落库后 `messages_json` 中对应项的 `sender_type` 字段值为整数 `4`(未知),`from` 为空或 userid 原值

#### Scenario: sender_type 与 from 随 messages_json 透传落库且不改表结构

- **WHEN** `ChatPersister.persist_by_date` 将按日期+群分组后的消息 upsert 到 `chat_record_days`
- **THEN** 每条消息对象的 `sender_type`(整数)与 `from`(名称)字段随 `messages_json` JSON 数组原样写入数据库
- **AND** `chat_record_days` 表不新增任何列、不产生该表的 alembic 迁移文件

#### Scenario: 仅已知群且允许类型的消息才带 sender_type

- **WHEN** 一条消息的 roomid 为采集到的任意群(全量拉取下所有出现的群均视为已知群,不再以"客户群/含机器人"为门槛),且 msgtype 在 `ALLOWED_MSGTYPES`(text/image)中
- **THEN** 该消息进入 `messages_json` 并产生 `sender_type`(客户群补录成功时正常标记 1/2/3,非客户群或补录失败时归为 `4`)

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

### Requirement: 采集不做目标日期过滤

`daily_chat_sync` 采集链路 SHALL NOT 构建或维护「目标日期列表」。SDK 基于全局单调递增的 `last_seq` 游标增量拉取，拉到的消息天然只属于「上次游标之后」的新消息；其归属日历日期由 `msgtime`（东八区）自然决定。拉取到的**所有群聊消息**（解密后 `roomid` 非空、msgtype 在允许集合内）SHALL 全部入库，SHALL NOT 因不属于某预设日期集合而被 `not_in_target` 丢弃。跨日边界（启动当天凌晨）消息按 msgtime 归当天全部落库。

`get_missing_dates`、`get_seq_before_date`、`_build_target_dates_async` SHALL 被删除（无有效调用）。

#### Scenario: SDK 增量拉取的所有群聊消息全部入库

- **GIVEN** 任务从 `last_seq` 增量拉取，拉到跨多日（昨天、今天凌晨）的群聊消息
- **WHEN** 消息经解密、格式化、按 msgtime 归日后分组
- **THEN** 所有群聊消息全部按各自 `msgtime` 归日入库，无任何消息因「不在目标日期」被丢弃
- **AND** 单聊消息（roomid 为空）仍被排除（由格式化必填校验）

#### Scenario: 跨日边界凌晨消息全部落库

- **GIVEN** 任务于 2026-08-13 01:00 启动，`last_seq` 已越过 2026-08-12 末尾、进入 2026-08-13 时段
- **WHEN** 拉取到 `msgtime` 落在 2026-08-13 00:00~01:00 的群聊消息
- **THEN** 该消息归入 `collect_date=2026-08-13` 并落库
- **AND** 不被任何日期过滤丢弃

#### Scenario: 不再构建目标日期列表

- **WHEN** 采集任务初始化阶段执行
- **THEN** 不查询、不构建目标日期列表，不调用 `get_missing_dates`、`get_seq_before_date`
- **AND** `_build_target_dates_async` 函数及上述 repository 方法被删除

### Requirement: 群聊消息分批入库

`daily_chat_sync` 采集链路 SHALL 在每批 SDK 拉取+解密+格式化完成后（每批约 500 条原始消息），立即将该批消息按 `(collect_date, roomid)` 分组持久化到 `chat_record_days`，而非在内存中积累全部消息后一次性写入。每批持久化 SHALL 使用独立的 DB 事务（短 session，用时借、不用即还）。

分批写入 SHALL 与全量一次性写入保持相同的最终结果：所有被采集的消息最终写入对应 (date, roomid) 记录中，消息顺序与字段结构不变。逐批写入依赖 `upsert` 合并语义（按 `msgid` 去重）与 `mark_collected` 增量累计语义，SHALL NOT 因分批而重复或丢失消息。

#### Scenario: 一批消息拉取后立即入库

- **GIVEN** 采集任务正在拉取多批 SDK 消息
- **WHEN** 完成一批 SDK 拉取+解密+格式化，产出该批按日期+群分组的消息
- **THEN** 系统立即将该批消息写入 `chat_record_days`（独立 DB 事务）
- **AND** 不等待其余批次全部拉取完成才落库

#### Scenario: 多批次写入后最终结果一致

- **GIVEN** 一个群聊在某日有 1200 条消息，分 3 个 SDK 批次拉取（每批约 500 条）
- **WHEN** 采集任务完成全部 3 批拉取并逐批入库
- **THEN** 该日该群的 `chat_record_days.messages_json` 包含全部 1200 条消息
- **AND** `message_count` 为 1200
- **AND** 消息按 msgtime 升序排列（与全量写入一致）

#### Scenario: 中间批次失败不影响已入库批次

- **GIVEN** 第 1 批已成功写入并 commit，第 2 批处理时 DB 连接断开
- **WHEN** 采集任务异常终止
- **THEN** 第 1 批的消息已持久化保留在 `chat_record_days` 中
- **AND** 下次采集任务重跑时，第 1 批消息不因重复采集而产生重复记录（`upsert` 按 msgid 去重合并）

#### Scenario: 无新消息时不产生任何批次

- **GIVEN** 起始 seq 之后无任何新消息
- **WHEN** 采集任务执行 `fetch_day`
- **THEN** 不 yield 任何批次，不触发任何 `persist_by_date` 调用
- **AND** 采集任务正常结束（不报错）

### Requirement: 同日期同群聊消息合并写入

`ChatRecordRepository.upsert` SHALL 在目标 `(collect_date, roomid)` 已有记录时，将新消息**按 `msgid` 去重合并**到已有 `messages_json` 数组（后到的同 `msgid` 消息覆盖先到的），并将 `message_count` 更新为合并后的实际消息数。SHALL NOT 用新消息数组全量替换已有 `messages_json`。

#### Scenario: 已有记录时合并新增消息

- **GIVEN** `chat_record_days` 中 `(collect_date=2026-08-12, roomid=wr_A)` 已有 100 条消息
- **WHEN** 同一日期同一群聊的新一批 50 条消息（`msgid` 均不与已有重复）被 upsert
- **THEN** 该记录 `messages_json` 更新为 150 条（100 已有 + 50 新增）
- **AND** `message_count` 更新为 150

#### Scenario: 同 msgid 消息去重

- **GIVEN** `chat_record_days` 中已有消息包含 `msgid=msg_001`
- **WHEN** 新一批消息中也包含 `msgid=msg_001`
- **THEN** `messages_json` 中仅保留一条 `msgid=msg_001`，内容为新一批的版本
- **AND** `message_count` 不因该重复消息增加

#### Scenario: 新群聊首次写入行为不变

- **GIVEN** `chat_record_days` 中不存在 `(collect_date, roomid)` 的记录
- **WHEN** 一批消息被 upsert 到该 (date, roomid)
- **THEN** 系统新建一行，`messages_json` 为该批全部消息，`message_count` 为该批消息数

### Requirement: 采集进度 partial/success 状态机

`CollectionTracker.status` SHALL 支持 `partial`（当天仅采到部分）与 `success`（完整采完）两种取值。当天日期（`collect_date` == 当天）的消息持久化时 SHALL 标记为 `partial`；历史日期（`collect_date` 早于当天）SHALL 翻转为 `success`——由包含该日期消息的批次持久化触发，或由每轮采集收尾的「历史日期翻尾」步骤统一完成（将 `collect_date < 当天` 且 `status = partial` 的记录批量翻转为 `success`），二者满足其一即可；翻尾步骤保证静默日（跨日后不再有该日期新消息到达）也能翻转为 `success`，读取端按 `success` 过滤不受影响。补拉窗口/缺失日期判定机制已随「采集不做目标日期过滤」需求移除，本需求不再依赖。`mark_collected` 对已存在的 tracker 记录 SHALL 累加 `message_count`（累加本次净增消息数，非原始批大小）、`last_seq` 取较大值，而非覆盖，以支持同一天多轮采集。

#### Scenario: 启动当天采集成 partial

- **GIVEN** 2026-10-13 全天 interval 采集多轮执行，每轮均有当日新消息
- **WHEN** 当日任一轮持久化完成
- **THEN** `collection_tracker` 中 `collect_date=2026-10-13` 的记录 `status=partial`，`message_count` 为各轮净增累加值

#### Scenario: 次日重采翻转 success

- **GIVEN** `collect_date=2026-10-13` 记录 `status=partial`
- **WHEN** 2026-10-14 00:05 的采集批次含 2026-10-13 23:59 的消息并持久化
- **THEN** 该记录 `status` 翻转为 `success`（无需整日重采）

#### Scenario: partial 日期视为缺失纳入补拉

- **GIVEN** `collect_date=2026-10-13` 记录停留在 `status=partial`，且跨日后该日期再无新消息到达
- **WHEN** 补拉窗口机制已随「采集不做目标日期过滤」需求移除，不再有重采路径
- **THEN** 由每轮采集收尾的翻尾步骤将该记录翻转为 `success`（见下述场景），读取端按 `success` 过滤不受影响

#### Scenario: 静默日经翻尾步骤翻转 success

- **GIVEN** `collect_date=2026-10-13` 记录 `status=partial`，且 2026-10-14 凌晨无任何 2026-10-13 日期的新消息到达
- **WHEN** 2026-10-14 任一采集轮执行收尾翻尾步骤
- **THEN** `collect_date=2026-10-13` 记录 `status` 翻转为 `success`，无需重新拉取消息

#### Scenario: message_count 累加净增量、last_seq 取较大值

- **GIVEN** `collection_tracker` 已有 `(collect_date=2026-10-13, status=partial, message_count=30, last_seq=1500)` 的记录
- **WHEN** 同日期第二批消息（80 条，msgid 均不与已有重复，最大 seq=2000）采集完成并 `mark_collected`
- **THEN** 记录更新为 `message_count=110`（累加净增量 80）、`last_seq=2000`（取较大值）

### Requirement: 消息时间按东八区归日

采集链路将消息 `msgtime`（毫秒时间戳）转换为日历日期以决定其归属 `collect_date` 时，SHALL 使用东八区（UTC+8）时区，SHALL NOT 依赖服务器/容器的本地时区。启动当天 `today` 的取值 SHALL 同样使用东八区基准，与 `collect_date` 时区一致。

#### Scenario: UTC 服务器下东八区凌晨消息归日正确

- **GIVEN** 服务器/容器运行在 UTC 时区
- **WHEN** 一条 `msgtime` 对应东八区 2026-08-12 00:30 的群聊消息被处理
- **THEN** 该消息被归入 `collect_date=2026-08-12`，而非 2026-08-11

### Requirement: 分钟级增量采集触发

聊天记录采集 SHALL 由 interval 触发器驱动，默认每 5 分钟执行一轮，间隔 SHALL 可经配置项调整（默认 5、下限 1 分钟）。每轮从上次游标（seq）增量拉取，采集范围、消息过滤、发送者标记、图片资产登记、按天+群持久化等语义与既有需求完全一致；本能力其他需求中所述采集链路（原文称 `daily_chat_sync`）自本需求生效起由 interval 采集任务承载。被停用的每日采集任务定义 SHALL 从调度器持久化存储中清除（墓碑机制），SHALL NOT 继续按旧 cron 触发。同轮次任务执行超过间隔时 SHALL 不并发执行（单实例互斥）。

#### Scenario: 按配置间隔触发

- **WHEN** 调度器以默认配置运行
- **THEN** 采集任务每 5 分钟触发一轮，每轮仅拉取上次游标之后的新消息

#### Scenario: 游标断点续拉不受频率影响

- **GIVEN** 上一轮采集推进游标至 seq=2000 后调度器重启
- **WHEN** 采集任务再次触发
- **THEN** 从 seq=2000 继续增量拉取，重启期间的消息不丢失、不重复入库

#### Scenario: 旧每日任务停用不重复触发

- **WHEN** 新 interval 采集任务注册、旧每日任务 id 进入墓碑清单后调度器启动
- **THEN** 调度器持久化存储中旧任务定义被清除，仅存在 interval 采集任务

#### Scenario: 单实例互斥

- **WHEN** 某轮采集执行耗时超过触发间隔
- **THEN** 下一轮触发不与执行中任务并发，待其完成后合并执行

### Requirement: 全量成员同步独立为每日任务

全量群成员同步 SHALL 从采集任务中移出，由独立的每日定时任务承载：以 `chat_record_days` 保留期内（近 30 天）出现过的群（distinct roomid，有消息即有行）为已知群集合，逐群刷新成员并按既有语义 upsert（含跳过群详情获取失败的群、限频节奏、`update_existing` 更新名称/类型）。分钟级采集轮 SHALL NOT 执行全量成员同步；批内发送者未命中时的按需整群补录行为保持不变。

#### Scenario: 采集轮不做全量成员同步

- **WHEN** 一轮 interval 采集完成消息持久化
- **THEN** 该轮不逐群调用群详情接口做全量成员刷新

#### Scenario: 每日任务全量刷新成员

- **WHEN** 每日成员同步任务触发
- **THEN** 对 `chat_record_days` 近 30 天出现过的全部群逐群刷新成员并写入 `wecom_external_users`，群详情获取失败的群被跳过且不中断任务

#### Scenario: 批内按需补录保持不变

- **WHEN** 采集轮某批出现 `wecom_external_users` 未命中的发送者
- **THEN** 仍按既有规则触发整群补录并回填 `sender_type`，补录失败归为 4（未知）

### Requirement: 群详情接口结果跨轮缓存

采集轮内对群详情接口（`get_group_detail`）的调用结果 SHALL 缓存于 Redis 并跨采集轮复用：成功结果（群详情 dict）与失败结果（False）均缓存，缓存键按 roomid 区分、带 TTL（默认 24 小时，可配置）。缓存命中时 SHALL NOT 重复调用企微接口；TTL 过期或缓存缺失时调用一次并回写缓存。缓存 SHALL NOT 改变发送者标记与降级规则的语义（缓存 False 与现场调用 False 的降级行为一致）。

#### Scenario: 缓存命中不调接口

- **GIVEN** 群 R 的详情结果已在缓存中（当日早间采集轮写入）
- **WHEN** 后续采集轮再次需要群 R 的详情
- **THEN** 直接使用缓存结果，不调用企微群详情接口

#### Scenario: 失败结果同样缓存且降级一致

- **GIVEN** 群 R 非客户群，群详情接口返回失败，结果 False 已入缓存
- **WHEN** 后续采集轮遇到群 R 的未命中发送者
- **THEN** 不再重复调用群详情接口，未命中发送者直接归为 4（未知），与现场调用失败的降级行为一致

#### Scenario: TTL 过期后重新获取

- **GIVEN** 群 R 的详情缓存已超过 TTL
- **WHEN** 采集轮再次需要群 R 的详情
- **THEN** 重新调用群详情接口并回写缓存
