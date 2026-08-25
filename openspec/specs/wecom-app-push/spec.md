# wecom-app-push Specification

## Purpose

定义后端向企业微信自建应用推送应用消息（text/markdown）的能力边界：推送客户端的进程内唯一性、access_token 生命周期管理、接收人三态寻址（成员/部门/标签）、内容长度边界与错误处理语义。

## Requirements

### Requirement: 推送客户端进程内唯一

系统 SHALL 以进程级单例形式提供企微应用推送客户端，同一进程内多次获取得到同一实例，其底层 HTTP 连接池复用（不随单次推送创建销毁）。进程退出时 SHALL 提供统一的连接池关闭入口，供 api/consumer/scheduler 三个进程入口在 shutdown 阶段调用。单例 SHALL 提供测试重置钩子，重置后下一次获取创建全新实例（含全新事件循环相关状态）。

#### Scenario: 同进程多次获取同一实例

- **WHEN** 同一进程内先后两次获取推送客户端
- **THEN** 两次返回同一实例，底层 HTTP 连接池仅初始化一次

#### Scenario: 测试重置后获取新实例

- **WHEN** 调用测试重置钩子后再次获取推送客户端
- **THEN** 返回全新实例，不残留前一实例的连接与 token 缓存状态

### Requirement: access_token 缓存与失效自愈

系统 SHALL 缓存企微 access_token（有效期 7200s，提前 5 分钟主动刷新），并发请求触发刷新时 SHALL 由锁串行化避免重复取 token。当发送返回 token 失效错误码（40014/42001）时，系统 SHALL 使缓存失效并立即重试一次发送，重试仍失败则按发送失败处理。

#### Scenario: token 有效期内不重复获取

- **WHEN** 缓存的 token 距过期超过 5 分钟，连续发起多次推送
- **THEN** 仅复用缓存 token，不调用 gettoken 接口

#### Scenario: token 失效自动重试

- **WHEN** 发送接口返回 errcode 40014 或 42001
- **THEN** 清除 token 缓存，重新取 token 并立即重试一次发送；重试成功则本次推送视为成功

### Requirement: 接收人三态寻址

推送接口 SHALL 支持按成员（userid 列表）、部门（partyid 列表）、标签（tagid 列表）三种寻址方式的任意组合，配置来源为 `WEWORK_BOT_RECEIVERS`（成员）与 `WEWORK_BOT_TAGS`（标签）。`to_user` 含 `@all` 时 SHALL 全员推送并忽略部门与标签参数。三种寻址均未配置时 SHALL 跳过推送并记 warning 日志，不抛异常。

#### Scenario: 按标签推送

- **WHEN** 仅配置标签（如 tagid=24）且未配置成员列表
- **THEN** 消息以 totag 寻址推送给该标签下全部成员，标签成员在企微后台增减后无需改配置即生效

#### Scenario: 成员与标签同时配置

- **WHEN** 同时配置成员列表与标签列表
- **THEN** 一次推送同时携带 touser 与 totag，两类接收人各收一条

#### Scenario: 无任何接收人跳过推送

- **WHEN** 成员、部门、标签均未配置
- **THEN** 记 warning 日志说明跳过原因，推送流程不执行，不抛异常

### Requirement: 消息内容长度截断

text 与 markdown 消息内容 SHALL 按 UTF-8 字节上限 2048 截断，超出时截断并在尾部追加省略提示。截断逻辑 SHALL 保证不产生半截多字节字符。

#### Scenario: 超长 markdown 截断

- **WHEN** 推送的 markdown 内容编码后超过 2048 字节
- **THEN** 内容被截断至 2048 字节以内并追加省略提示，推送正常送达不被企微拒绝

### Requirement: 发送结果结构化返回

推送 SHALL 返回结构化结果（成功标志、errcode、errmsg、无效接收人列表、msgid），不向上层抛出网络或业务异常。当企微返回部分接收人无效（invaliduser/invalidparty/invalidtag/unlicenseduser）时，发送仍视为执行，系统 SHALL 解析无效列表记 warning 日志。

#### Scenario: 部分接收人无效

- **WHEN** 企微返回 errcode=0 且带 invaliduser 字段
- **THEN** 结果标记为发送成功，无效成员列表被解析并记 warning 日志

#### Scenario: 网络异常不向上抛

- **WHEN** 推送请求发生网络超时或连接异常
- **THEN** 记 warning 日志并返回失败结果（errcode 置 -1），调用方流程不被中断
