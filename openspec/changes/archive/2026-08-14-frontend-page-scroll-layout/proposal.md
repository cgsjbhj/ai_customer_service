## Why

群聊记录、群聊摘要、已入库知识、外部用户 4 个页面内容一旦超过视口高度，就会把整页撑开、触发浏览器**窗口滚动条**（而非内容区内部滚动），在 1366×768 等笔记本上尤其明显。需做一次前端界面优化：让内容区按需内部滚动、表格随窗口自适应撑满。

## What Changes

- 新增可选的内容区滚动布局组件 `PageLayout`（header/body/footer 三 slot + 高度约束），页面按需包裹。
- 4 个页面重构为使用 `PageLayout`；表格高度从写死 `:max-height="600"` 改为 `:flex-height` 动态撑满视口。
- 不修改全局 `DefaultLayout`，不动后端。

## Capabilities

无（纯前端 UI 重构，无 spec 级行为变更；本变更 `.openspec.yaml` 已设 `skip_specs: true`）。

## Impact

- 新增：`frontend/src/components/common/PageLayout.vue`
- 修改：`frontend/src/views/knowledge/KnowledgeView.vue`
- 修改：`frontend/src/views/wecom-users/WecomUserView.vue`
- 修改：`frontend/src/views/chat-records/ChatRecordView.vue`
- 修改：`frontend/src/views/chat-summaries/GroupDailyChatSummaryView.vue`
- 新增测试：`frontend/tests/unit/PageLayout.spec.ts`
- 不影响后端接口与数据模型。
