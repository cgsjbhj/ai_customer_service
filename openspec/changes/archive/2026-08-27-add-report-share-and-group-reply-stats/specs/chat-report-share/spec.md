## Purpose

报告分享：把聊天记录分析报告渲染为静态 HTML 托管到腾讯云 COS，以不可猜测 token 链接经企微机器人分发给管理层；token 存 Redis 有效期 30 天，报告重新生成时旧 token 立即失效。

## ADDED Requirements

### Requirement: 分享链接签发与复用

系统 SHALL 为已生成（status=succeeded 且 Markdown 非空）的报告签发分享链接：token 为加密安全随机串，静态 HTML 上传 COS 后以其访问 URL 作为分享链接。同一报告在 token 有效期内重复请求分享 MUST 复用既有 token 与链接，不重复上传。

#### Scenario: 首次分享签发新链接

- **WHEN** 对某日某时段已生成的报告请求分享
- **THEN** 系统生成新 token、渲染 HTML 上传 COS、写入 Redis 记录（有效期 30 天）并返回 COS 访问 URL

#### Scenario: 有效期内重复分享复用链接

- **WHEN** 报告已有未过期的分享 token 时再次请求分享
- **THEN** 系统直接返回既有链接，不生成新 token、不重新上传

#### Scenario: 报告未生成不可分享

- **WHEN** 对不存在或未成功生成的报告请求分享
- **THEN** 系统返回业务错误提示，不签发 token

### Requirement: 分享文件资产登记

系统 SHALL 为每个分享 HTML 文件登记文件资产记录，引用计数 MUST 为 1（防止被零引用清理任务删除），业务模块标识为报告分享，上传来源使用专用枚举值（3=报告分享HTML）。

#### Scenario: 上传成功登记资产

- **WHEN** 分享 HTML 上传 COS 成功
- **THEN** 文件资产记录以 ref_count=1 落库，包含 COS 对象 Key 与访问 URL

### Requirement: 报告重新生成使旧 token 失效

系统 SHALL 在报告重新生成成功时使该报告既有分享失效：删除 Redis 中该报告的 token 记录，并删除旧分享 HTML 的 COS 对象与文件资产记录。COS 删除等网络 IO MUST NOT 在数据库事务内执行。

#### Scenario: 重生成后旧链接失效

- **WHEN** 某报告存在有效分享链接且该报告被重新生成成功
- **THEN** 旧 token 从 Redis 删除、旧 COS 文件被删除，旧链接不再可访问

#### Scenario: 清空重生成同样失效

- **WHEN** 以清空重生成（clear_existing）方式重建某报告
- **THEN** 该报告旧分享 token 与 COS 文件同样被清除

### Requirement: 分享过期自动清理

系统 SHALL 使分享 token 在签发 30 天后自动过期，并通过定时任务清理过期分享的文件资产与 COS 对象。有效期天数 MUST 可通过配置调整。

#### Scenario: 到期清理

- **WHEN** 分享文件资产记录创建时间超过配置的有效期天数
- **THEN** 定时任务递减其引用计数并在事务外删除 COS 对象与资产记录

### Requirement: 企微机器人推送分享链接

系统 SHALL 提供触发分享链接推送的接口：确保分享链接已签发后，通过既有企微应用推送通道将含链接的消息发送给配置的接收人（含标签 24）。推送失败 MUST NOT 影响链接签发结果，仅记录告警日志。

#### Scenario: 推送成功

- **WHEN** 对已生成报告请求推送分享链接
- **THEN** 接收人收到包含报告日期、时段与分享链接的企微消息

#### Scenario: 推送失败不影响分享

- **WHEN** 分享链接已签发但企微推送失败
- **THEN** 接口仍返回分享链接，推送失败仅记日志

### Requirement: 每日定时推送分享链接

系统 SHALL 提供每日 08:30（Asia/Shanghai）定时任务：为前一日成功生成的报告签发（或复用）分享链接，并通过企微机器人推送。任务 MUST 支持配置开关，开关默认关闭。

#### Scenario: 开关开启时定时推送

- **WHEN** 自动推送开关开启且到达每日 08:30
- **THEN** 系统为前一日成功生成的各时段报告签发分享链接并推送含链接的企微消息

#### Scenario: 开关关闭时不推送

- **WHEN** 自动推送开关关闭
- **THEN** 定时任务不签发分享也不推送

#### Scenario: 前一日无成功报告

- **WHEN** 前一日没有任何成功生成的报告
- **THEN** 定时任务跳过推送，仅记录日志

### Requirement: 分享页面静态可访问

分享链接 SHALL 指向 COS 上的独立静态 HTML 文件，无需登录即可访问，页面适配企微移动端浏览，样式内联不依赖前端应用。

#### Scenario: 免登录打开报告

- **WHEN** 接收人在企微中点击分享链接
- **THEN** 浏览器直接打开静态 HTML 报告页，无需登录系统
