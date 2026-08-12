## MODIFIED Requirements

### Requirement: 全量群聊消息采集

`daily_chat_sync` 采集链路 SHALL 采集存档范围内**所有群聊**的 text/image 消息,不再以"客户群 / 包含机器人 `maiyun`"作为拉取门槛。单聊(1对1)消息(解密后 `roomid` 为空)SHALL 继续被排除。群名与成员信息**尽力而为**:能通过群详情接口获取的(客户群)正常回填 `room_name` 与发送者信息;无法获取的(非客户群、内部群、已解散、跨企业)消息仍须落库,`room_name` 为空、发送者按降级规则标记。

解密阶段 SHALL 容忍企微会话存档 C-SDK 明文 JSON 中**未转义的控制字符**(`U+0000`–`U+001F`,含真实换行 `\n`=0x0A、制表 `\t`=0x09、回车 `\r`=0x0D 等)。当 `DecryptData` 返回的明文字符串值内含此类裸控制字符时,解析 SHALL 成功、消息 SHALL 被采集落库,SHALL NOT 因 JSON 解析错误丢弃该消息。消息正文内容(含真实换行等)原样保留写入 `messages_json`。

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
