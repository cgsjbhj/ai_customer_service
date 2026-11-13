# Tasks

## 1. 前端：同意直接应用

- [x] 1.1 `BindingSyncReviewView.vue` 移除同意按钮的 NPopconfirm 包裹，单击直接调 `onDecide(r, 'approve')`（拒绝按钮不动）；更新 vitest：点击同意不再出现确认气泡且直接调用审核接口（`BindingSyncReviewView.spec.ts` 既有用例调整 + 新增无确认断言）
- [x] 1.2 `cd frontend && npx vitest run` 全部通过

## Workflow follow-up

- 部署后让审核同事过一遍批量审核手感；如反悔可按本变更 design 回滚
