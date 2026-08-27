## Why

严格 TypeScript 检查阻止前端生产镜像构建，导致更新无法上线。

## What Changes

- 为聊天分析表格回调提供明确的记录类型，消除隐式 `any`。
- 修正房间筛选器的布尔选择值与 Naive UI 选项类型。

## Capabilities

### New Capabilities
- `frontend-production-type-safety`: 前端页面必须通过严格 TypeScript 生产构建。

### Modified Capabilities

无。

## Impact

- `frontend/src/views/chat-analysis/ChatAnalysisView.vue`
- `frontend/src/views/rooms/RoomView.vue`
- 不影响后端接口和 Kubernetes 清单。
