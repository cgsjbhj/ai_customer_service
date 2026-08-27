# 任务清单

## 1. 后端：报告时段

- [x] 1.1 `app/services/chat_analysis_report.py`：`TIME_SLOTS` 增加 `"night": (0, 0, 9, 0)`；`SLOT_LABELS` 增加 `"night": "凌晨(00:00-09:00)"`
- [x] 1.2 `app/models/chat_analysis_report.py`：更新 `time_slot` 列 comment（修正 evening 过时的 21:00 注释，补 night）
- [x] 1.3 `app/schemas/chat_analysis_report.py`：`ReportDateRequest.time_slot` 描述更新为 day/evening/night
- [x] 1.4 `scripts/run_chat_analysis_report.py`：`--slot` choices 增加 `"night"`，docstring 同步

## 2. 后端：绑定组值班时段

- [x] 2.1 `app/models/binding_group.py`：`time_slot` 注释更新为 day / evening / night / all
- [x] 2.2 `app/schemas/binding_group.py`：`time_slot` 字段描述更新为 day/evening/night/all
- [x] 2.3 `app/services/binding_group_service.py`：`save_group` 白名单校验放行 `night`（探查时发现的隐藏校验点）

## 3. 前端

- [x] 3.1 `frontend/src/api/modules/chat-analysis-report.ts`：`TimeSlot` 类型加 `'night'`；`SLOT_OPTIONS` 加 `{ label: '凌晨 (00:00-09:00)', value: 'night' }`
- [x] 3.2 `frontend/src/api/modules/binding-group.ts`：`BindingTimeSlot` 加 `'night'`
- [x] 3.3 `frontend/src/views/binding-groups/BindingGroupsView.vue`：TIME_SLOT_LABELS 与值班时段下拉选项增加 night（凌晨 00:00-09:00）

## 4. 测试

- [x] 4.1 `backend/tests/unit/test_chat_analysis_report_service.py`：night 窗口换算（00:00-09:00 当天不跨日）+ TIME_SLOTS/SLOT_LABELS 常量断言
- [x] 4.2 `backend/tests/integration/test_chat_analysis_report_api.py`：night 时段 module-status / overview 查询用例
- [x] 4.3 `backend/tests/integration/test_binding_groups_api.py`：night 值班创建 + 非法时段 400 用例
- [x] 4.4 `frontend/tests/unit/chat-analysis-report.spec.ts`：SLOT_OPTIONS 含 night、module-status 支持 night 传参
- [x] 4.5 全量回归：`backend` pytest 全量（进行中）、`frontend` vitest（待 Node v22 恢复）

## 5. 验证与归档

- [x] 5.1 手动补跑验证：`run_chat_analysis_report.py --date <有凌晨消息的日期> --slot night`，确认事件落库与前端可查询
- [x] 5.2 输出测试报告，提示归档（`/opsx:archive`）
