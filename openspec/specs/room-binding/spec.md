# room-binding Specification

## Purpose
统一群-员工绑定：以「群 ↔ 员工/部门」单层绑定关系取代绑定组聚合模型，为报告配对/归因口径、超时提醒负责人路由提供同一数据源，并治理绑定覆盖率缺口。

## Requirements

### Requirement: 统一绑定模型与有效回复人解析

系统 SHALL 以 `room_bindings` 表维护群绑定关系：每行为一个绑定目标（`target_type` ∈ {staff, department} + `target_id`），同一群可绑定一至多个员工与部门。群的有效回复人集合 SHALL 为全部绑定员工与部门展开（在职成员）的企微 userid 并集；负责模式 SHALL 按并集人数派生（1 人=exclusive，≥2 人或含部门=shared）。部门成员增减 SHALL 按查询时实时展开生效（不落快照）。

#### Scenario: 单人绑定独占

- **WHEN** 群 R 仅绑定 1 名员工
- **THEN** R 的有效回复人集合为该员工的 wx_user_id 单例，负责模式为 exclusive

#### Scenario: 多人绑定并集共享

- **WHEN** 群 R 绑定员工 A、B
- **THEN** 有效回复人集合为 {A, B}，负责模式为 shared

#### Scenario: 部门绑定展开全员

- **WHEN** 群 R 绑定部门 D（在职成员 X、Y、Z）
- **THEN** 有效回复人集合含 X、Y、Z 的 wx_user_id，负责模式为 shared

#### Scenario: 部门成员变动实时生效

- **GIVEN** 群 R 绑定部门 D
- **WHEN** D 新入职成员 W（未改动任何绑定行）
- **THEN** 下次解析 R 的有效回复人集合即包含 W

### Requirement: 配对与归因口径切源

报告配对口径解析（`map_roomid_to_bound_responders` / `resolve_responders` 等价能力）SHALL 改读统一绑定；SHALL NOT 再读取或维护 `owner:{roomid}` 隐式绑定组。绑定口径读取源 SHALL 支持配置切换（`unified` 默认 / `legacy` 回退旧三表），用于回滚与对账。

#### Scenario: 统一源解析

- **WHEN** 报告以默认配置生成
- **THEN** 各群有效回复人并集来自 room_bindings 解析结果

#### Scenario: legacy 回退

- **WHEN** 配置切换为 legacy 后重新生成报告
- **THEN** 口径回退到旧绑定组三表解析，行为与切换前一致

### Requirement: 绑定管理接口

系统 SHALL 在群管理（rooms）模块提供绑定管理接口：保存（按群全量替换绑定集合，支持员工与部门混合）、查询（群 → 绑定明细，部门绑定附带展开成员预览）、清空。接口 SHALL 校验员工/部门存在，非法目标返回业务错误；SHALL 遵循既有统一响应与认证规则（POST）。

#### Scenario: 全量替换保存

- **WHEN** 对群 R 提交绑定集合 [员工 A, 部门 D]
- **THEN** R 的绑定行被替换为这两条，解析并集 = A + D 全员

#### Scenario: 非法目标报错

- **WHEN** 提交不存在的 staff_id / department_id
- **THEN** 返回业务错误，绑定不变更

### Requirement: 绑定页面交互与动效

群绑定管理页 SHALL 支持员工/部门混合多选绑定；**共享组（binding-groups）页面、路由与导航入口 SHALL 移除**。页面交互 SHALL 流畅不生硬：绑定行增删、抽屉/弹窗开合、列表加载 SHALL 有统一时长与缓动的过渡动效，加载态使用骨架屏，禁止无过渡的硬切跳变。

#### Scenario: 绑定变更行内过渡

- **WHEN** 用户保存群绑定后列表刷新
- **THEN** 新增/移除的绑定行以过渡动画呈现（有 transition 应用），非瞬时跳变

#### Scenario: 加载骨架屏

- **WHEN** 绑定明细加载中
- **THEN** 展示骨架屏占位，完成后过渡为内容

#### Scenario: 共享组入口消失

- **WHEN** 用户进入管理端导航
- **THEN** 不存在共享组页面入口，直访路由被重定向/404

### Requirement: 迁移与只读过渡

系统 SHALL 提供幂等数据迁移：owner 隐式绑定组 → 对应单人绑定；显式绑定组 → 组内全部群 × 组内全部成员逐一绑定。迁移 SHALL 可重放不产生重复行。旧三表 SHALL 保留；旧 binding-groups 接口中读接口保留可用、写接口返回业务错误（只读过渡期）；报告与绑定解析默认不再读旧表。

#### Scenario: 迁移幂等重放

- **WHEN** 迁移脚本执行两次
- **THEN** 绑定行不重复（唯一键幂等），第二次执行新增 0 行

#### Scenario: 旧写接口只读化

- **WHEN** 调用旧 binding-groups 保存/删除接口
- **THEN** 返回业务错误提示已由统一绑定取代

### Requirement: 绑定覆盖率治理

报告 SHALL 输出「未绑定活跃群清单」（报告期内有消息但无任何绑定的群，含群名与消息数），随报告数据存储并可在前端查看，用于推动补绑；清单缺失 SHALL NOT 阻断报告生成。

#### Scenario: 输出未绑定清单

- **GIVEN** 报告日存在无绑定但有消息的群
- **WHEN** 报告生成
- **THEN** 报告数据含未绑定活跃群清单

#### Scenario: 全绑定日清单为空

- **WHEN** 报告期所有活跃群均已绑定
- **THEN** 清单为空列表，报告正常生成
