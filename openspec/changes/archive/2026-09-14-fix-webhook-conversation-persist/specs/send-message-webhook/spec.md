## ADDED Requirements

### Requirement: webhook 入口拒收回声消息
webhook 端点 SHALL 拒收本系统机器人自身消息的回推：请求 `messageId` 以 `gm-` 为前缀（该前缀由本系统发送适配器生成，随消息被外部平台原样回带）时，SHALL 在责任链执行前记录 warning 日志并以成功空响应（HTTP 200 + 空消息对）短路返回；MUST NOT 发布任务，MUST NOT 返回非 2xx 状态（避免外部平台重推）。

#### Scenario: 回声请求入口短路
- **WHEN** webhook 请求的 messageId 以 `gm-` 为前缀
- **THEN** 记录 warning 日志后返回 200 空消息对
- **AND** 不执行图片合并/@剥离/发布等任何 stage，不产生新任务

#### Scenario: 正常请求不受影响
- **WHEN** webhook 请求的 messageId 为外部平台原生格式（如 `ww2026…`）
- **THEN** 正常进入责任链处理
