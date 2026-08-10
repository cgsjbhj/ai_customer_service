# special-group-responder-binding Specification

## Purpose
特殊分组多负责人配对口径：通过配置定义特殊群分组（群名前缀 + 共享负责人列表），构建配对口径时特殊群的有效回复人集合为「特殊负责人 ∪ 已绑定负责人」，其余绑定群口径不变；员工时效归属仍按实际回复人统计。

## Requirements

### Requirement: 特殊分组配置

系统 SHALL 通过配置定义特殊分组规则（沿用 config.py 现有 CHAT_ANALYSIS_* 配置模式）：

- `CHAT_ANALYSIS_SPECIAL_GROUP_NAME_PREFIXES`：群名前缀列表（如 `["【央厨】", "【新架构】", "【轻巧】"]`）
- `CHAT_ANALYSIS_SPECIAL_GROUP_OWNER_USER_IDS`：共享负责人 wx_user_id 列表（如 `["zhibanjingli", "linyanchan", "tanzhengrong", "TianYi", "zouye"]`）

规则 MUST 为配置驱动，MUST NOT 在业务代码中硬编码群名或 userid。

#### Scenario: 修改配置生效

- **WHEN** 运维在配置中追加新的群名前缀或负责人 userid
- **THEN** 下次报告生成时新规则生效，无需修改业务代码

### Requirement: 配对口径并集

系统 SHALL 在生成聊天分析报告构建配对口径时：群名以任一特殊前缀开头的群，其有效回复人集合为「特殊负责人集合 ∪ 该群已绑定负责人」；其余绑定群口径不变（仅绑定负责人）。口径构建逻辑 MUST 收敛在 room_service 的单一函数中（返回 `roomid → 有效回复人 userid 集合`），报告 service MUST NOT 感知特殊分组规则细节。

#### Scenario: 特殊群多人回复均有效

- **WHEN** 群「【央厨】VIP值班群」无绑定负责人，客户提问后 linyanchan（在特殊负责人列表中）回复
- **THEN** 该回合配对成功，不计入未回复/超时

#### Scenario: 特殊群非负责人回复无效

- **WHEN** 群「【央厨】VIP值班群」中，不在特殊负责人列表且未绑定的员工回复客户提问
- **THEN** 该回复不参与配对，回合仍按未回复口径统计

#### Scenario: 并集规则

- **WHEN** 群「【新架构】测试群」已绑定负责人 wx_a，特殊负责人列表含 wx_b
- **THEN** wx_a 与 wx_b 的回复均为有效回复

#### Scenario: 普通绑定群不受影响

- **WHEN** 群「普通客户群」绑定负责人 wx_a，特殊分组配置存在
- **THEN** 仅 wx_a 的回复为有效回复，口径与变更前一致

### Requirement: 员工时效归属不变

特殊群中值班经理的回复 MUST 仍按实际回复人归属到员工时效统计（谁回复算谁的）；本变更仅调整配对口径，MUST NOT 改变员工时效归属与超时会话清单的展示逻辑。

#### Scenario: 时效归属

- **WHEN** 值班经理 tanzhengrong 在特殊群回复了 3 个回合
- **THEN** 员工时效分布表中这 3 个回合归属 tanzhengrong，与变更前口径一致
