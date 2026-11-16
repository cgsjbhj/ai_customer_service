# Tasks

## 1. 后端：摘要补位

- [x] 1.1 `reply_timeout_state.py` 新增 `is_placeholder_excerpt` 纯函数（空 / 占位集合 / `【{msgtype}】` / `[{msgtype}]` 形态）；`on_customer_message` 传参本条摘要是否占位；单测覆盖各形态
- [x] 1.2 `reply_timeout_turn.lua` customer 归入分支支持占位补位（ARGV 追加 0/1 标志；占位→文本时 HSET excerpt，first_at/ZADD 分数不动）；`tests/integration/test_reply_timeout_lua.py` 补用例：图片开回合→文本补位、文本回合不覆盖、重投幂等、闭合不受影响
- [x] 1.3 `reply_timeout_processor.py` 传递 msgtype/content 支撑占位判定；跑 `tests/unit/test_reply_timeout_processor.py` 通过

## 2. 前端：查看消息入口与定位

- [x] 2.1 `TimeoutRecordsView.vue` 事件行加「查看消息」按钮，按 first_at(CST) 拼 `chat-records?roomid=&date=&t=` 跳转；vitest：链接参数正确（含跨日边界日期换算）
- [x] 2.2 `ChatRecordView.vue` 支持 query 初始化（roomid/date 预填筛选）+ `t` 消息时间滚动定位；vitest：带参挂载后筛选生效、定位调用
- [x] 2.3 `cd frontend && npx vitest run` 全部通过

## 3. 集成验证

- [x] 3.1 后端全量 pytest 通过；本地端到端：发图片消息开回合 → 文本消息补位 → 超时后推送文案与记录页摘要均为文本内容；「查看消息」跳转后定位到原图片消息附近
- [ ] 3.2 生产部署后抽一条新架构「【图片】」历史之外的新事件验证摘要补位生效

## Workflow follow-up

- 与 timeout-filter-pool 的记录页改造（勾选列）合并发布时注意表格列宽
- 验证后 `/opsx:archive`（按在途链序）
