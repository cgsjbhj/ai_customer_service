# chat-report-share Specification（变更增量）

## MODIFIED Requirements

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
