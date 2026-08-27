## Removed Requirements

### Requirement: 特殊分组配置

**Removed**: 被 `room-staff-assignment-binding` 取代。多人共管不再通过 `CHAT_ANALYSIS_SPECIAL_GROUP_NAME_PREFIXES` + `CHAT_ANALYSIS_SPECIAL_GROUP_OWNER_USER_IDS` 配置项定义，改由 `room_staff_assignments` 数据驱动；历史配置数据在迁移中一次性灌入绑定表（`time_slot='all'`）后下线该配置项。

### Requirement: 配对口径并集

**Removed**: 「群名前缀匹配特殊分组 → 并集共享负责人」的口径被 `room-staff-assignment-binding` 的「按 `(roomid, time_slot)` 读绑定表」取代；特殊群现在通过绑定多人在对应时段实现共享口径，不再依赖群名前缀。

### Requirement: 员工时效归属不变

**Removed**: 该需求的前提（「本变更仅调整配对口径，不改变员工时效归属」）不再成立——本变更显式将员工时效按负责模式拆为独占/共享双轨并改变共享组归责口径（见 `staff-timeliness-reporting` 的 MODIFIED/ADDED 需求）。共享群回复仍按实际回复人归属，但未回复改计团队协同漏接而非个人。
