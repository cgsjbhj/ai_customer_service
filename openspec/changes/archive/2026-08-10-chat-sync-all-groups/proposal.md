## Why

`daily_chat_sync` 定时任务拉取聊天记录时,只放行"企微**客户群**且包含机器人 `maiyun`"的群消息(`_ensure_known_rooms` 用 `groupchat/get` 验证,`90501` 非客户群 / `49008` 已解散 / `92002` 跨企业 返回 `False` 即跳过)。来自非客户群、内部群、不含机器人的群的消息被**静默丢弃**(仅 debug 日志),任务仍正常完成、无任何报错暴露,导致聊天内容不完整且难以排查。

数据源「会话内容存档」`GetChatData` 本身能返回存档范围内员工的全部会话(含非客户群/内部群),是采集链路在主动过滤。业务诉求:聊天内容应全量拉取入库。

## What Changes

- 拉取范围从"仅客户群且含 `maiyun`"扩展为"**所有群聊**"(含非客户群、内部群、不含机器人的群)
- **单聊(1对1)仍跳过**:解密消息 `roomid` 为空,`_format` 必填校验已拦截,不引入单聊
- 群名/发送者信息**尽力而为**:客户群正常补全 `room_name` 与成员;非客户群拿不到 → `room_name` 为空、发送者 `sender_type=4`(未知)、`from_user_name` 回退 userid
- `_ensure_known_rooms` 语义重构:所有出现的 roomid 都视为已知群,不再因群验证失败(`groupchat/get` 返回 `False`)而丢弃消息;`get_group_detail` 结果缓存复用,只用于尽力解析群名/成员
- `_resolve_senders` 与 `sync_all_known_members`:对已验证失败(缓存为 `False`)的群跳过补录/成员同步,避免对每个非客户群重复调用失败 API
- 消息类型保持 `text/image`,不做 backfill(历史已被跳过的消息不主动重放)
- 下游(群日摘要、分析报告、rooms 表同步)**不改**,自然接受更多数据带来的副作用

## Capabilities

### New Capabilities

- 无

### Modified Capabilities

- `chat-record-sync`:采集范围从"仅已知客户群"扩展为"所有群聊";非客户群消息不再被丢弃,群名/发送者信息降级处理

## Impact

- `scheduler/chat_sync/fetcher.py`:`_ensure_known_rooms`、`_group_by_date`、`_resolve_senders`、`sync_all_known_members` 及内部缓冲(`_known_roomids`/`_room_name_map`/`_room_detail_cache`)语义变更
- `tests/unit/test_chat_sync_fetcher.py`:`test_unknown_room_message_is_dropped` 场景失效,需更新并新增降级用例
- `tests/unit/test_fetcher_sender_resolve.py`:适配非客户群补录跳过逻辑
- `openspec/specs/chat-record-sync/spec.md`:Requirement/Scenario 从"仅已知群才保留"更新为"所有群"
- 数据量:单日入库消息量随非客户群覆盖而上升;`rooms` 表同步可能出现群名为空的行
- 无数据库迁移、无前端改动、无新增/变更 API
