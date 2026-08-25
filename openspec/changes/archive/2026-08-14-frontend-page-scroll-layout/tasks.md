## 1. 新建滚动布局组件

- [x] 1.1 新建 `frontend/src/components/common/PageLayout.vue`：header/default/footer 三 slot，根 `height: calc(100vh - 104px)` + flex 纵向 + overflow hidden，body `flex:1; min-height:0; overflow:auto`
- [x] 1.2 新增 `frontend/tests/unit/PageLayout.spec.ts`：验证 header/body/footer 三 slot 渲染

## 2. 重构已入库知识页

- [x] 2.1 `KnowledgeView.vue` 包裹 PageLayout：header=搜索卡，body=表格卡（表格 `:flex-height`、去掉 `:max-height="600"`），footer=游标分页条；去掉 `.knowledge-view` 的 `padding:16px`

## 3. 重构外部用户页

- [x] 3.1 `WecomUserView.vue` 包裹 PageLayout：header=搜索卡，body=表格卡（表格 `:flex-height`、去掉 `:max-height="600"`，分页走表格内建 `pagination`）；去掉 `.wecom-user-view` 的 `padding:16px`

## 4. 重构群聊记录页

- [x] 4.1 `ChatRecordView.vue` 包裹 PageLayout：header=日期筛选，body=群聊列表卡（表格 `:flex-height`），footer=`GPagination`；保留「群聊记录」标题语义

## 5. 重构群聊摘要页

- [x] 5.1 `GroupDailyChatSummaryView.vue` 包裹 PageLayout：header=日期筛选，body=摘要列表卡（表格 `:flex-height`），footer=`GPagination`；保留「群聊摘要」标题语义

## 6. 验证

- [x] 6.1 `cd frontend && npx vitest run` 全量通过
- [x] 6.2 `cd frontend && npx prettier --write src/components/common/PageLayout.vue src/views/knowledge/KnowledgeView.vue src/views/wecom-users/WecomUserView.vue src/views/chat-records/ChatRecordView.vue src/views/chat-summaries/GroupDailyChatSummaryView.vue && npx eslint .` 无错误无警告
- [ ] 6.3 浏览器切到 4 个页面，1366×768 及以上分辨率确认无窗口滚动条、表格自适应撑满、表头/侧边栏固定
