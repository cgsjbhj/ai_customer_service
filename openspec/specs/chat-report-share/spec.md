# chat-report-share Specification

## Purpose

报告分享：把聊天记录分析报告渲染为自包含静态 HTML 托管到腾讯云 COS，以后端渲染接口（`{REPORT_SHARE_PAGE_BASE_URL}/share/report/{token}`）免登录访问，token 存 Redis 有效期 30 天，报告重新生成时旧 token 立即失效，并支持企微机器人推送分发。

## Requirements

### Requirement: 分享链接签发与复用

系统 SHALL 为已生成（status=succeeded）的报告签发分享链接：token 为加密安全随机串，静态 HTML 由报告结构化数据（JSON 列 + 群回复/咨询量/超时会话聚合查询）渲染后上传 COS，返回的分享链接 SHALL 指向后端渲染接口（`{REPORT_SHARE_PAGE_BASE_URL}/share/report/{token}`）而非 COS 直链。同一报告在 token 有效期内重复请求分享 MUST 复用既有 token 与链接，不重复上传。基础 URL 未配置时系统 MUST 返回明确的业务错误。

#### Scenario: 首次分享签发新链接

- **WHEN** 对某日某时段已生成的报告请求分享
- **THEN** 系统生成新 token、从结构化数据渲染 HTML 上传 COS、写入 Redis 记录（有效期 30 天）并返回渲染接口 URL

#### Scenario: 有效期内重复分享复用链接

- **WHEN** 报告已有未过期的分享 token 时再次请求分享
- **THEN** 系统直接返回既有链接，不生成新 token、不重新上传

#### Scenario: 报告未生成不可分享

- **WHEN** 对不存在或未成功生成的报告请求分享
- **THEN** 系统返回业务错误提示，不签发 token

#### Scenario: 基础 URL 未配置

- **WHEN** REPORT_SHARE_PAGE_BASE_URL 为空时请求签发分享
- **THEN** 系统返回提示配置缺失的业务错误，不上传文件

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

系统 SHALL 提供触发分享链接推送的接口：确保分享链接已签发后，通过既有企微应用推送通道将含链接的消息发送给接收人。手动推送与每日定时推送 SHALL 使用同一接收人配置源：控制中心「报告推送」配置（`report_push.receivers` 及标签配置），未配置时回落环境变量默认接收人（含标签 24）；手动推送 MUST NOT 绕过该配置直读环境变量。推送失败 MUST NOT 影响链接签发结果，仅记录告警日志。

#### Scenario: 推送成功

- **WHEN** 对已生成报告请求推送分享链接
- **THEN** 接收人收到包含报告日期、时段与分享链接的企微消息

#### Scenario: 手动推送遵循控制中心配置

- **WHEN** 控制中心「报告推送」已配置接收人 A、B（环境变量默认接收人为 C），用户在报告页点击手动推送
- **THEN** 消息发送给 A、B，C 不因手动推送被使用

#### Scenario: 未配置时回落环境变量

- **WHEN** 控制中心「报告推送」未配置接收人，用户手动推送
- **THEN** 消息发送给环境变量默认接收人（含标签 24）

#### Scenario: 推送失败不影响分享

- **WHEN** 分享链接已签发但企微推送失败
- **THEN** 接口仍返回分享链接，推送失败仅记日志

### Requirement: 每日定时推送分享链接

系统 SHALL 提供每日 08:30（Asia/Shanghai）定时任务：为前一日成功生成的报告签发（或复用）分享链接，并通过企微机器人推送。任务 MUST 支持配置开关，开关默认关闭。前一日报告中 `time_slot="month"` 的月报 MUST 被排除在本聚合推送之外（月报由月报任务自身的推送通道在生成后即时推送）。

#### Scenario: 开关开启时定时推送

- **WHEN** 自动推送开关开启且到达每日 08:30
- **THEN** 系统为前一日成功生成的各时段报告签发分享链接并推送含链接的企微消息

#### Scenario: 开关关闭时不推送

- **WHEN** 自动推送开关关闭
- **THEN** 定时任务不签发分享也不推送

#### Scenario: 前一日无成功报告

- **WHEN** 前一日没有任何成功生成的报告
- **THEN** 定时任务跳过推送，仅记录日志

#### Scenario: 月末日期不含月报链接

- **WHEN** 月末次日 08:30 聚合推送时，前一日（月末）同时存在 day/evening 日报与 month 月报记录
- **THEN** 推送仅包含 day/evening 时段报告链接，month 月报不参与

### Requirement: 分享页面静态可访问

分享链接 SHALL 指向免登录的后端渲染接口：接口校验 token 后从 COS 读取静态 HTML 并以 `text/html; charset=utf-8` 返回，浏览器（含企微内置浏览器）MUST 直接渲染页面而非触发文件下载。token 失效或不存在时接口 SHALL 返回友好的失效提示页。

#### Scenario: 免登录打开报告

- **WHEN** 接收人在企微中点击分享链接
- **THEN** 浏览器直接渲染静态 HTML 报告页，无需登录系统、无需下载文件

#### Scenario: 链接失效

- **WHEN** 打开的链接 token 已过期或不存在
- **THEN** 接口返回提示"链接已失效或过期"的页面

### Requirement: 静态报告页内容与样式

系统生成的分享 HTML SHALL 为单文件自包含页面（内联 CSS 与原生 JS，不依赖前端应用资源），按系统页面十大模块（一览图 KPI、超时会话清单、员工时效分布、员工群回复统计、行为数据、需求分析清单、服务效果分析、产品/活动问题、客户咨询量 TOP、实施/回访纪要）组织内容，视觉样式（配色、卡片、统计卡、表格、标签、区块标题）SHALL 与系统内报告页面保持一致，并适配移动端窄屏（viewport、表格横向滚动、响应式栅格）。页面 SHALL 采用与平台页一致的左侧栏目导航 + 内容区布局（窄屏收纳为可展开形态），栏目切换 SHALL 带平滑过渡动画，各栏目 SHALL 提供与平台页同等口径的客户端筛选与 CSV 导出（含页面级「导出全部」，导出内容为当前筛选条件下的全部数据行、跨客户端分页，详见 chat-report-section-export）。页面头部 SHALL 仅展示"聊天分析报告、报告日期、时段"，MUST NOT 出现模型名称与提示词版本等实现细节。无数据的模块 SHALL 整块省略。所有来自用户会话内容的自由文本 MUST 经 HTML 转义以防止 XSS。渲染器升级（渲染版本号变更）后，既有有效 token 的分享页在下次访问时 MAY 继续返回旧版静态文件，重新生成报告时按既有失效规则重建为新版。

#### Scenario: 页面样式与系统一致

- **WHEN** 分享 HTML 在手机浏览器打开
- **THEN** 十大模块以与系统页面一致的卡片、统计卡、表格、标签样式呈现，左侧导航可切换栏目，窄屏下导航收纳且表格可横向滚动

#### Scenario: 头部不含实现细节

- **WHEN** 渲染分享页头部
- **THEN** 仅展示报告标题、日期与时段，不出现"模型"与"提示词版本"字样

#### Scenario: 内容转义防注入

- **WHEN** 报告数据中的文本字段包含 HTML 或 script 标签
- **THEN** 渲染输出对其转义，页面不执行任何注入脚本

#### Scenario: 空模块省略

- **WHEN** 某模块对应数据为空（与 module-status 同口径）
- **THEN** 分享页不渲染该模块区块，导航中亦不出现该栏目

#### Scenario: 栏目切换与筛选导出

- **WHEN** 接收人在分享页切换栏目、使用筛选或点击导出
- **THEN** 切换带平滑动画，筛选即时生效并显示计数，导出生成带 BOM 的 CSV 且含当前筛选命中的全部数据行（含非当前分页的行）

#### Scenario: 纪要栏目渲染

- **WHEN** 报告含纪要数据（minutes_json 非空）且分享页生成
- **THEN** 分享页出现「实施/回访纪要」栏目，以指标卡 + 提交情况汇总条 + 纪要卡片流形态渲染（每条一卡，含五段式点评与可展开原文），文本完整转义

### Requirement: 分享链接渲染接口

系统 SHALL 提供免登录的分享页渲染接口 `GET /share/report/{token}`（浏览器链接直开场景，属页面型 GET 例外）：以 token 查 Redis 分享记录定位 COS 对象并代理返回静态 HTML；token 无效返回 404 提示页，COS 读取异常返回 500 提示页并记录告警日志。该接口 MUST 挂载于全局认证之外，且响应 MUST NOT 缓存（Cache-Control: no-cache）。

#### Scenario: 有效 token 返回报告页

- **WHEN** 携带有效 token 请求 GET /share/report/{token}（无登录态）
- **THEN** 接口返回 200 与 text/html 报告页

#### Scenario: 无效 token 返回失效页

- **WHEN** 携带过期或不存在的 token 请求
- **THEN** 接口返回 404 与"链接已失效或过期"提示页

#### Scenario: COS 读取失败

- **WHEN** token 有效但 COS 对象读取抛异常
- **THEN** 接口返回 500 提示页并记录异常日志
