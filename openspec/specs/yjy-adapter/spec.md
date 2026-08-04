# yjy-adapter Specification

## Purpose
有机云（YJY）适配器，实现 BaseAdapter 抽象接口，提供登录鉴权、token 缓存、文本/图片消息发送及 401 自动重试能力。

## Requirements
### Requirement: 适配器抽象基类
系统 SHALL 定义适配器抽象基类 `BaseAdapter`，声明 `login()` 和 `send_message()` 两个抽象方法。所有外部系统适配器 MUST 继承此类。

#### Scenario: 抽象方法声明
- **WHEN** 查看 `BaseAdapter` 类定义
- **THEN** 存在 `async login() -> str` 抽象方法（返回 accessToken）
- **AND** 存在 `async send_message(content, conversation_id, is_group_chat, msg_type) -> bool` 抽象方法（返回发送成功/失败）

### Requirement: 有机云登录鉴权
`YJYAdapter` 的 `login()` 方法 SHALL 向有机云 `/robotapi/client/auth` 发起 POST 请求，携带 `accessKey` 和 `accessSecret`。成功时 SHALL 将 `accessToken` 和 expireAt 写入 Redis key `adapter:token:{robot_key}`，TTL 取 `expireMinutes`。调用 `login()` 时若已有有效 token（未过期）则 SHALL 直接返回缓存 token。

#### Scenario: 首次登录获取 token
- **WHEN** adapter 初次调用 `login()` 且 Redis 中无缓存 token
- **THEN** 向 `/robotapi/client/auth` POST accessKey/accessSecret
- **AND** 将 accessToken 和 expireAt 写入 Redis，设置 TTL 为 expireMinutes*60 秒
- **AND** 返回 accessToken

#### Scenario: 缓存 token 有效直接返回
- **WHEN** 调用 `login()` 且 Redis 中存在有效 token（expireAt > now）
- **THEN** 不发起 HTTP 请求，直接返回缓存的 accessToken

#### Scenario: 缓存 token 过期重新登录
- **WHEN** 调用 `login()` 且 Redis 中 token 已过期（expireAt <= now）
- **THEN** 重新向认证接口发起 POST 请求获取新 token

### Requirement: 有机云发送文本消息
`YJYAdapter` 的 `send_message()` SHALL 在 msg_type 为 text 时向 `/wxworkapi/message/exchange` POST 发送文本消息。请求体 SHALL 包含 `type="robot.msg.send"`、`content`、`friends` 数组等字段。发送前 SHALL 校验 token 有效性，token 过期则先调用 `login()` 刷新。

#### Scenario: 发送文本消息成功
- **WHEN** 调用 `send_message()` 且 msg_type 为 text，token 有效
- **THEN** 向 `/wxworkapi/message/exchange` POST 文本消息体
- **AND** 返回 True

#### Scenario: 发送前 token 过期自动刷新
- **WHEN** 调用 `send_message()` 时发现 token 已过期
- **THEN** 先调用 `login()` 获取新 token
- **AND** 使用新 token 发起消息发送请求

### Requirement: 有机云发送图片消息
`YJYAdapter` 的 `send_message()` SHALL 在 msg_type 为 image 时向 `/wxworkapi/message/exchange` POST 发送图片消息。请求体 SHALL 包含 `type="robot.msg.send"`、`pic`（COS 下载地址）、`friends` 数组等字段。

#### Scenario: 发送图片消息成功
- **WHEN** 调用 `send_message()` 且 msg_type 为 image，pic 为有效 COS URL
- **THEN** 向 `/wxworkapi/message/exchange` POST 图片消息体
- **AND** 返回 True

### Requirement: 401 未认证自动重试
`send_message()` 收到 401/未认证响应时，SHALL 强制重新调用 `login()` 获取新 token 并重试发送。重试最多 3 次，每次重试 SHALL 记录日志（含 robotKey 和重试序号）。

#### Scenario: 第一次 401 重试成功
- **WHEN** `send_message()` 收到有机云返回 code=1000（用户认证失败）
- **THEN** 记录 WARNING 日志，调用 `login()` 强制刷新 token，重试发送消息
- **AND** 重试成功返回 True

#### Scenario: 连续 3 次 401 仍失败
- **WHEN** `send_message()` 重试 3 次后仍收到认证失败响应
- **THEN** 记录 ERROR 日志，返回 False

#### Scenario: 其他错误不重试
- **WHEN** `send_message()` 收到非认证类错误（如 5000 服务器繁忙）
- **THEN** 不重试，记录 ERROR 日志，返回 False
