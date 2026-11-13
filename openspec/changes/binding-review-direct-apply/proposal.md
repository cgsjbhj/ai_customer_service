# Proposal

## Why

控制中心绑定关系审核页的「同意」操作目前挂二次确认气泡（NPopconfirm「同意即在系统中更新该群绑定关系，确认？」），而 binding-sync spec 本就定义「同意即在系统中直接更新绑定关系」——审核人点同意时决策已完成，二次确认纯属重复操作，拖慢批量审核。

## What Changes

- 审核页「同意」按钮去掉二次确认：单击即应用改绑（保留现有成功/失败反馈）
- 「拒绝」操作保持现状（仍走确认气泡）不变

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `binding-sync`: 「审核应用」requirement 明确——同意操作单击直接应用，MUST NOT 弹出二次确认

## Impact

- **前端**：`frontend/src/views/binding-sync/BindingSyncReviewView.vue`（移除同意按钮的 NPopconfirm 包裹）；对应 vitest 断言更新
- **后端**：无改动（应用接口与校验不变）
