# chat-record-room-auto-register Specification

## Purpose
群主数据的自动注册与批量预同步。

## Requirements
### Requirement: 群日摘要自动注册群主数据

群日摘要处理每条群日采集记录时，SHALL 在生成摘要前确保该群已注册于 `rooms`（不存在则按 `roomid` + `room_name` 新增），MUST NOT 因群未预登记而漏处理或漏进入后续报告口径。

#### Scenario: 新群首次被摘要处理即注册

- **WHEN** 群日摘要任务处理一条 `rooms` 中不存在的群 G 记录
- **THEN** 处理前在 `rooms` 新增 G（roomid + room_name），随后正常生成摘要，且 G 进入后续聊天分析报告的群集合

#### Scenario: 已注册群不重复新增

- **WHEN** 群日摘要任务处理一条 `rooms` 中已存在的群 G 记录
- **THEN** 不新增重复记录（按 `roomid` 幂等），摘要照常生成

### Requirement: 批量入口预同步群列表

群日摘要批量入口 SHALL 在逐条处理前执行一次从采集记录到 `rooms` 的批量同步（按 `roomid` 幂等），作为逐条 upsert 的双保险。

#### Scenario: 批量入口先同步

- **WHEN** 调用群日摘要批量处理多个日期
- **THEN** 先把涉及日期的全部群批量同步到 `rooms`，再逐条生成摘要
