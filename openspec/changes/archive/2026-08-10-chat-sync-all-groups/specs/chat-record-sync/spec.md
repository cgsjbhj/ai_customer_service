## ADDED Requirements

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

## MODIFIED Requirements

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
