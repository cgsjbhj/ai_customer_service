# Design

## Context

绑定双轨现状：`Room.owner`（单人，展示快照 + 导出）与 `BindingGroup` 三表（报告口径权威源，含 3753 个 `owner:{roomid}` 隐式组、1 个显式组「新架构」）。报告配对按 `resolve_responders` 并集过滤有效回复。生产实证（2026-10-17）：绑定口径承认率 4.8%（295 被过滤 + 203 无绑定），AI 组（新架构）成员指标被显著压低——结构性双轨漂移 + 绑定覆盖缺口并存。见 proposal.md 的实证数据。

## Goals / Non-Goals

**Goals：**
- 单层绑定模型（群↔员工/部门）成为唯一口径源；隐式组与组模型退役（旧表只读保留）。
- 报告/归因/（后续）超时提醒共用同一 resolver；绑定口径可配置回退（unified|legacy）。
- 前端：群绑定页支持员工/部门混合多选，交互流畅（过渡动效/骨架屏）；共享组页面移除。
- 覆盖率治理：报告输出未绑定活跃群清单，让数据缺口可见可补。

**Non-Goals：**
- 超时提醒本体、控制中心/动态配置（独立变更）。
- 绑定行生效时段（值班分班）——部门绑定承接，后续需要再立项。
- 按群阈值覆盖的实现（仅保证模型可扩展，不落字段）。
- 全站动效体系改造（本变更只落绑定相关页面；全局专项另行提出）。

## Decisions

### D1. 表结构：单层 room_bindings，owner 降级为派生快照

`room_bindings(id, roomid, target_type ∈ {staff, department}, target_id, is_deleted, created_at/created_by…)`，唯一约束 `(roomid, target_type, target_id)`（幂等迁移依赖）。`Room.owner_staff_id/owner_wx_user_id/owner_name` **保留为展示用派生快照**：仅当绑定恰好为单人时回填，多人/部门置空——兼容既有导出与列表展示，不再反向同步任何隐式组。

### D2. 解析：新 resolver + 部门实时展开 + 负责模式派生

`RoomBindingRepository.resolve_responders(roomids)`：一次批量查询绑定行 → 员工绑定直接取 `staffs.wx_user_id`，部门绑定 JOIN `staffs`（在职、未删）展开为成员并集 → 按群聚合并集。负责模式：并集 1 人=exclusive，≥2 或含部门=shared（沿用既有快照语义，归因代码零改动）。部门成员变动天然实时（查询时展开，无快照失效问题）。报告三槽共用同一绑定集（无时段维度）。

### D3. 口径切源与回滚开关

`config.BINDING_SOURCE: str = "unified"`（可选 `legacy`）。`map_roomid_to_bound_responders` 按开关分派到新 resolver 或旧 `BindingGroupRepository.resolve_responders`；默认 unified，回滚改 env 即可（旧表只读保留、旧代码路径不删，过渡期后清理再立项）。

### D4. 迁移：幂等脚本 + 对账输出

一次性脚本（可重放）：① 隐式组 `owner:{roomid}` → `(roomid, staff, owner_staff_id)` 单人绑定；② 显式组 → 组内全部群 × 全部成员逐一绑定；③ 唯一键冲突跳过。迁移结束输出对账（各来源行数、总绑定群数、与旧口径并集 diff 样例）。回填 `Room.owner` 快照。**迁移不产生覆盖率**——无绑定群保持无绑定，由 D6 治理。

### D5. 前端：绑定页改造 + 动效标准 + 共享组下线

rooms 页绑定交互改为「员工/部门混合多选」（部门选择器带成员预览），保存走全量替换接口。动效标准（本变更内统一 token）：过渡时长 150–250ms、统一缓动曲线；绑定行增删用列表过渡（`<TransitionGroup>` 或组件库等价物）；加载用骨架屏；弹窗/抽屉开合带过渡。移除 `binding-groups` 路由、页面与导航入口（直访重定向到群管理）。

### D6. 覆盖率治理：未绑定活跃群清单

报告生成时计算「报告期内有消息但 room_bindings 无绑定」的群（群名+消息数），存入报告 JSON 新字段；前端报告页新增治理栏展示。同时保留既有 `unmatched_responders`（回复人不在绑定内的治理）——两者互补：一个是群维度缺口、一个是人维度缺口。

### D7. 超时提醒联动（预留）

后续超时提醒的负责人路由直接消费 D2 resolver（部门=全员，已确认）；按群阈值覆盖经配置中心落库后由提醒侧读取，绑定模型无需变更。

## Risks / Trade-offs

- [口径跳变] 切 unified 后绑定并集与旧口径不同，员工回复类指标会跳变（预期回升）→ 发布说明标注；上线首日用 legacy/unified 双跑对账（同日报告重算 diff）。
- [迁移覆盖缺口] 迁移只搬存量，4.8% 承认率中的无绑定群仍无绑定 → D6 清单推动补绑；管理端可批量按部门绑定补齐。
- [部门展开成本] resolver 每次报告 JOIN 展开，群量级数千、部门成员量级百内，可控；不做缓存。
- [值班场景弱化] 夜班值守原来靠组时段表达 → 部门绑定承接（如「夜班值班」部门）；若实际运营强依赖分班，后续绑定行加生效时段字段（Open Question 留关注）。
- [旧接口只读过渡的边界] 只读期长短未定 → 以报告侧清理与旧页面下线完成为退出条件，清理再立项。

## Migration Plan

1. 后端发版：新表 + alembic + 迁移脚本执行（幂等）+ 双 resolver（默认 unified）+ 新接口 + 旧接口只读化。
2. 首日对账：用 legacy 重算同日报告 diff 绑定口径，确认无解析异常后维持 unified。
3. 前端发版：绑定页改造 + 共享组下线。
4. 回滚：`BINDING_SOURCE=legacy` + 前端回退版本即可；新表数据保留不影响旧链路。
5. 验证：次日报告承认率对账（预期显著高于 4.8% 基线）；未绑定清单驱动补绑。

## Open Questions

- 值班分班是否为强需求（决定是否要在绑定行加生效时段字段）——上线后按运营反馈定，不阻塞本变更。
