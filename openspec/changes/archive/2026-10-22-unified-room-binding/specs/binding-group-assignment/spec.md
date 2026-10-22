# Spec Delta

## REMOVED Requirements

### Requirement: 绑定组聚合根

**Reason**: 组模型（组→成员+群+时段聚合）反直觉、维护成本高，被统一群绑定（`room-binding`：群↔员工/部门单层关系）取代。
**Migration**: 显式组的「成员 × 群」关系经幂等迁移脚本写入 `room_bindings`；旧三表保留只读，旧读接口可用、写接口只读化。

### Requirement: 班次由绑定组时段表达

**Reason**: 时段维度随组模型退役；第一版统一绑定全天生效，简化口径。
**Migration**: 值班分班场景由部门绑定承接（如「值班组」部门）；如确需按时段生效，后续在绑定行增加生效时段字段再立项。

### Requirement: 负责模式派生或显式

**Reason**: 组级显式 mode（exclusive/shared/auto）与成员并集派生规则复杂且易漂移。
**Migration**: 负责模式按统一绑定并集人数自动派生（1 人=exclusive，≥2 人或含部门=shared），由 `room-binding` 能力承载。

### Requirement: 配对口径数据驱动

**Reason**: 能力保留但数据源切换——不再从绑定组三表解析。
**Migration**: 报告配对口径改读 `room_bindings`（部门展开并集），由 `room-binding` 能力承载；保留 `legacy` 配置回退旧源以支持回滚对账。

### Requirement: 群负责人快捷入口生成隐式绑定组

**Reason**: 3753 个 `owner:{roomid}` 隐式组是双轨漂移的结构根源（绕过 `bind_owner` 入口的写入即失同步）。
**Migration**: 单人绑定直接表达为一条 room_bindings 绑定行；`Room.owner_*` 保留为展示用派生快照（仅单人绑定时回填），隐式组随迁移转为正式绑定行。

### Requirement: 回复事件快照负责模式与值班时段

**Reason**: 值班时段随组模型退役；负责模式快照语义不变。
**Migration**: 回复事件快照继续记录负责模式（派生规则如上）；值班时段字段停止写入（历史报告数据保留不受影响）。
