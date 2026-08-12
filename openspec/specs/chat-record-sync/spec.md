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
