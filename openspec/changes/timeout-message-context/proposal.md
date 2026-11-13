# Proposal

## Why

超时提醒已在生产运行，但「首条消息为图片/语音等非文本」的回合（新架构客户群高发，实测 11-13 当日 16 条事件中 3 条）摘要只显示占位符「【图片】」——推送与记录页都看不出客户到底问了什么；且回合摘要固定为开回合那条消息，紧随其后的文本（真实问题所在）也不会补位。运营侧无法判断该提醒是否需要处理。

## What Changes

- **回合摘要补位**：回合以非文本消息开启（摘要为占位符）时，回合内后续**首条文本**客户消息 SHALL 补位更新摘要（单向：占位→文本，不改首条消息时间与回合判定）；推送与事件落库自然携带补位后的摘要
- **超时记录页消息入口**：每条事件提供「查看消息」入口，跳转聊天记录页并带群/日期/消息定位参数；聊天记录页支持查询参数初始化（roomid + 日期 + 消息时间定位）
- 无 DDL、无推送通道变更

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `reply-timeout-reminder`: 「回合状态机」requirement 扩展——摘要补位语义；「超时事件记录」requirement 扩展——事件行提供跳转该群当日聊天记录的入口

## Impact

- **后端**：`app/core/lua_scripts/reply_timeout_turn.lua`（customer 归入路径占位补位）、`app/services/reply_timeout_state.py`（占位判定与传参）、`app/services/reply_timeout_processor.py`（传递消息类型）；Lua/processor 单测
- **前端**：`frontend/src/views/timeout-records/TimeoutRecordsView.vue`（查看消息入口）、`frontend/src/views/chat-records/ChatRecordView.vue`（query 参数初始化与定位）；vitest
- **兼容**：既有回合行为不变（首条时间/闭合/幂等/提醒 once 均不动）；旧回合摘要保持原值
