# message-from-user-resolve Specification

## Purpose
在采集存储消息时，将已解析的用户名称写入消息体的 `from_user_name` 字段，使消息查询接口直接暴露用户真实名称，无需运行时查表转换。

## ADDED Requirements

### Requirement: 采集存储时在消息体中写入 from_user_name

系统 SHALL 在 `ChatFetcher._group_by_date` 对消息分组格式化时，在每条消息体中新增 `from_user_name` 字段。该字段的值等于当前已解析的用户名称（即 `from` 字段的值），与 `from_user`（原始 userid）平级存放。

写入逻辑 MUST：
- `from_user == _target_userid`（机器人）→ `from_user_name` 设为机器人名称（表中映射名称或 `_target_userid` 原值兜底）
- 命中 `sender_map` 映射 → `from_user_name` 设为映射中的 name
- 未命中映射 → `from_user_name` 设为 `from_user` 原始 userid（兜底）
- `from_user` 字段保持原始 userid 不变
- `from` 字段保持现有值不变

此写入仅在采集链路中执行，不修改 `app` 业务层代码。

#### Scenario: 机器人消息写入 from_user_name

- **WHEN** 采集链路中一条消息 `from_user="jiedanzhuli6"`，表中记录 `name="接单助理6号"`
- **THEN** 消息体 `from_user_name="接单助理6号"`，`from_user="jiedanzhuli6"`，`from="接单助理6号"`，`sender_type=1`

#### Scenario: 客户消息写入 from_user_name

- **WHEN** 采集链路中一条消息 `from_user="lutao"`，sender_map 命中 `name="陆涛"`、`user_type=3`
- **THEN** 消息体 `from_user_name="陆涛"`，`from_user="lutao"`，`from="陆涛"`，`sender_type=3`

#### Scenario: 未命中映射时 from_user_name 兜底

- **WHEN** 采集链路中一条消息 `from_user="unknown_user"` 未命中任何映射
- **THEN** 消息体 `from_user_name="unknown_user"`，`from_user="unknown_user"`，`from="unknown_user"`，`sender_type=4`

### Requirement: ChatMessageItem 新增 from_user_name 字段

系统 SHALL 在 `ChatMessageItem` schema 中新增 `from_user_name: Optional[str] = None` 字段。当消息体中有 `from_user_name` 值时直接暴露，无值时（历史数据）为 `None`。

#### Scenario: 新采集消息显示 from_user_name

- **WHEN** `GET /chat-records/messages` 返回一条新采集的消息
- **THEN** 响应中包含 `from_user_name` 字段，值为用户真实名称

#### Scenario: 历史消息 from_user_name 为 None

- **WHEN** `GET /chat-records/messages` 返回一条已在库中的历史消息（老数据无 `from_user_name`）
- **THEN** 响应中 `from_user_name` 字段为 `None`
