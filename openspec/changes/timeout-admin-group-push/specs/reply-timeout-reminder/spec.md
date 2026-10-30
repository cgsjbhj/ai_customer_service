## ADDED Requirements

### Requirement: 管理群同步推送

系统 SHALL 支持将每轮扫描的超时提醒同步推送至内部管理群（企微群机器人 webhook）：当管理群推送开关开启且 webhook 地址有效时，本轮全部（含"推管理群"标记规则命中的）超时提醒 SHALL 聚合为**一条 digest**（群名、负责人、等待时长、问题摘要、命中规则）发送；仅命中未标记规则的超时 SHALL NOT 进入 digest。管理群推送失败 SHALL 仅记日志，SHALL NOT 影响负责人个人推送与事件落库。

#### Scenario: 本轮超时聚合一条 digest

- **WHEN** 本轮扫描产生 4 条标记规则命中的超时提醒
- **THEN** 管理群收到一条含 4 行摘要的 markdown 消息

#### Scenario: 未标记规则不进 digest

- **WHEN** 某超时命中未开启"推管理群"的规则
- **THEN** 负责人照常收到个人提醒，管理群 digest 不含该条

#### Scenario: webhook 失败不影响个人链路

- **WHEN** webhook 地址失效导致管理群推送失败
- **THEN** 记录失败日志，本轮负责人个人提醒与事件落库不受影响

#### Scenario: 开关关闭零管理群消息

- **WHEN** 管理群推送开关关闭
- **THEN** 无论规则标记如何，不产生任何管理群消息
