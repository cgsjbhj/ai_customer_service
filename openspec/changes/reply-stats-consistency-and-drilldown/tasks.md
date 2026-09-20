## 1. 后端口径修复

- [ ] 1.1 跑既有相关单测基线：`.venv/Scripts/python.exe -m pytest tests/unit/test_chat_analysis_report_service.py -v`，确认改动前全绿并记录（月报对应性用例一并确认）
- [ ] 1.2 在 `chat_analysis_report.py` 提取共用消息过滤函数（sender_type=2 且 窗口内 OR msgid∈extra_reply_msgids，参数均可选），`_compute_staff_message_counts` 改为基于它实现，验证既有计数单测全部通过（口径不变）
- [ ] 1.3 `_aggregate_group_reply_stats` 增加可选窗口参数并接入共用过滤函数（None 时不做窗口过滤），`process_slot` 调用点传入 `_slot_window_ms` 窗口与 `reply_msgids`；月报调用点不传，验证月报聚合单测行为不变
- [ ] 1.4 新增/更新单测覆盖 spec 场景：全部消息落在其它时段的员工不出现在本时段统计、回复群≥1⟹消息数≥1 不变式、跨窗补计消息同时计入回复量，`pytest tests/unit/test_chat_analysis_report_service.py -v` 全部通过

## 2. 后端明细接口

- [ ] 2.1 `app/schemas/chat_analysis_report.py` 新增明细请求/响应模型（report_date/time_slot/responder_wx_user_id；items 含 msgid/roomid/room_name/msgtime/slot/counted/content_preview），校验复用 `ReportDateRequest` 模式
- [ ] 2.2 `chat_analysis_report.py` 新增 `list_staff_reply_messages` service 方法：`_load_group_records` → `_build_groups_raw` → 过滤该员工全部 sender_type=2 消息 → 计算 slot（上海时区映射，异常标 unknown）与 counted（窗口 OR 跨窗补计，extra 集合取自 `list_slot_events` 的 reply_msgid）→ 按 msgtime 升序；month 槽直接返回空
- [ ] 2.3 `app/api/endpoints/chat_analysis_report.py` 新增 `POST /chat-analysis/group-reply-stats/messages` 端点（含报告不存在/月报槽返回空列表语义），在 `tests/integration/` 补集成测试：鉴权、正常明细、可复核性约束（计入条数=统计消息总数、计入去重群数=回复量）、空态、month 槽
- [ ] 2.4 后端全量测试：`.venv/Scripts/python.exe -m pytest --cov=app --cov-fail-under=70` 全部通过

## 3. 前端明细小窗

- [ ] 3.1 `src/api/modules/chat-analysis-report.ts` 新增明细接口封装与类型，vitest 通过
- [ ] 3.2 `ChatAnalysisView.vue` 员工群回复统计各分表增加操作列「消息」按钮 + NModal 滚动明细列表（发生时间/群名/所属时段/计入 NTag/内容预览；loading、错误、空态反馈；标题含员工名与时段），vitest 组件测试覆盖：打开加载、计入状态区分、空态、切换时段后刷新
- [ ] 3.3 前端全量测试：`npx vitest run` 全部通过

## 4. 端到端验证

- [ ] 4.1 本地起前后端，构造含跨时段消息的测试数据（或用本地 9/14 数据），验证：员工群回复统计行点开小窗明细与统计数字一致；GuanMaiKeFu3 类账号在 day 槽显示计入 0 + 明细全标 night/未计入；切换 evening/night 槽计入数互补
- [ ] 4.2 验证月报生成对应性核对无回归（重跑月报或对应单测），确认修复不破坏 daily→monthly 一致性检查
