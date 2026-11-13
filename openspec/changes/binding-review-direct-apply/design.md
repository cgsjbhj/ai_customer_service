# Design

## Context

`BindingSyncReviewView.vue:59` 同意按钮外包 `NPopconfirm`（文案「同意即在系统中更新该群绑定关系，确认？」）；`onDecide(row, 'approve')` 已是单步应用（调后端应用接口 + 成败 message）。spec「审核应用」本就要求同意即直接更新。

## Goals / Non-Goals

**Goals**：同意单击直达 `onDecide(row, 'approve')`。

**Non-Goals**：拒绝交互不变（保留确认气泡，防误点丢推断线索）；不改后端接口、权限、审计。

## Decisions

### D1. 仅移除同意侧 NPopconfirm，按钮文案不变

`h(NButton, {onClick: () => onDecide(r, 'approve')})` 直接绑定；成功/失败反馈沿用现有 `message.success/error`。**为何拒绝保留确认**：拒绝只是本次用户要求豁免确认的对象（「通过则直接改绑」），且拒绝后该提案线索沉没、需等下轮检查，误点成本高于同意。

## Risks / Trade-offs

- [误触同意] → 应用结果即时可见（列表状态刷新），且推断本身有每日检查纠偏，误触可再人工改绑；成本可接受。

## Migration Plan

前端单端发布；无后端/数据变更；回滚即回退前端。

## Open Questions

（无）
