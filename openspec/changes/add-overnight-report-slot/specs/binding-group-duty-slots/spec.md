# binding-group-duty-slots 规格增量

## ADDED Requirements

### Requirement: 绑定组凌晨值班时段

绑定组值班时段 SHALL 支持 `night`（凌晨 00:00-09:00），与 day / evening / all 并列。

#### Scenario: 创建 night 值班绑定组

- **WHEN** 创建绑定组时 time_slot 传 `night`
- **THEN** 创建成功，凌晨时段报告的回复人解析会匹配该组员工

#### Scenario: 回复人解析优先级

- **WHEN** 凌晨时段（time_slot=night）配对事件需要解析归属员工
- **THEN** 匹配 time_slot 为 `night` 或 `all` 的绑定组（与现有 `[slot, 'all']` 规则一致）

#### Scenario: 未配置 night 值班的软降级

- **WHEN** 某群绑定组仅配置 day/evening 值班且无 all 组
- **THEN** 凌晨时段该群回复人解析为空，计入未匹配/漏接统计，不报错

#### Scenario: 前端绑定组管理页

- **WHEN** 管理员在绑定组管理页选择值班时段
- **THEN** 下拉选项包含「凌晨 (00:00-09:00)」，选中保存后生效

## MODIFIED Requirements

（无既有 spec 文件，值班时段行为首次规约即上方 ADDED）

## Removed Requirements

（无）
