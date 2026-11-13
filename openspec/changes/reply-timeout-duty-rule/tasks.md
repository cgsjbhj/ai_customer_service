# Tasks

## 1. 时段判定修正（后端纯函数）

- [ ] 1.1 重写 `app/services/reply_timeout_rules.py::_in_schedule`：北京时间（zoneinfo）+ 分钟数比较 + 跨零点（含昨日窗口尾段归属），并让 `resolve_tiers` 接收的 now 支持任意时区（内部转北京）；补 `tests/unit/test_reply_timeout_rules.py` 用例：跨零点命中/不命中、星期按起始日、UTC 入参判定不变，验证 `pytest tests/unit/test_reply_timeout_rules.py` 全绿
- [ ] 1.2 `app/services/reply_timeout_remind.py::route_and_push_v2` 的 `now_dt` 构造改为 Asia/Shanghai（复用回合循环内 `resolve_tiers` 调用），跑 `tests/unit/test_reply_timeout_remind.py` 确认既有用例不受影响

## 2. 值班规则引擎（后端）

- [ ] 2.1 规则解析扩展：`resolve_tiers` 过滤出普通规则（type 缺省/normal）；新增 `resolve_duty(room_name, rules, now) -> List[DutyTier]`（时段+关键词过滤、返回 threshold/rule_name/notify_wx_ids）；单测覆盖 type 兼容（无字段=普通）与值班过滤，验证对应 pytest 文件通过
- [ ] 2.2 `scan_task.py` 最小阈值计算纳入值班规则阈值（遍历全部规则取 min），补断言用例：存在 300s 值班规则时 `min_ms=300_000`
- [ ] 2.3 `route_and_push_v2` 回合循环接入值班路由：`resolve_duty` 命中 → 值班对象未提醒且 `waited >= 阈值` → 聚合推送（与普通提醒按接收人合并）+ `mark_person_reminded` + 事件落库（rule_name=值班规则名）；`all_done` 纳入值班对象；补 `test_reply_timeout_remind.py` 场景：时段内提醒值班对象（未绑定）、同回合值班对象仅一次、绑定人全提醒完回合仍保留、时段外不触发
- [ ] 2.4 `system_config_service.save_timeout_rules` 校验扩展：type 枚举、值班规则 notify_wx_ids 非空且在职、星期/HH:MM 格式合法、非法整体拒绝；schema（`app/schemas/system_config.py`）与前端类型同步可选字段；补 `test_system_config_service.py` 用例（值班对象空拒、非法时段拒、旧规则兼容读）

## 3. 控制中心编辑器（前端）

- [ ] 3.1 `frontend/src/api/modules/reply-timeout.ts` 类型扩展（type/schedule 结构化），`ConsoleView.vue` 规则编辑器支持类型切换（条件渲染负责人/值班对象多选、切换清空）、星期多选（工作日/周末/每天快捷键）+ 起止时间 HH:MM（起>止提示「跨至次日」）、值班对象必填校验；补 vitest：新建值班规则保存载荷、跨零点提示、类型切换清理、必填拦截

## 4. 集成验证

- [ ] 4.1 后端全量 `cd backend && .venv/bin/python -m pytest`（Windows 用 `.venv/Scripts/python.exe`）全部通过；前端 `cd frontend && npx vitest run` 全部通过
- [ ] 4.2 本地起后端+前端，控制中心配置一条值班规则（工作日 00:00–23:59 当天即时段内、阈值 1 分钟、值班对象=测试号），配合调试手段触发一个超时回合，验证企微推送文案含规则名且事件落库；验证普通规则与全局开关行为不回归

## Workflow follow-up

- 生产部署后，管理员将现有「值班号规则」（1200s，staff_wx_ids=5 值班号）改存为值班类型并配置时段（工作日下班 + 周末，时间自定）
- 生产验证：时段内等一个自然超时回合，确认值班号收到企微提醒、`reply_timeout_events` 出现 rule_name=值班规则的事件
- 验证通过后 `/opsx:archive`（连同此前挂起的 reply-timeout-reminder / reply-timeout-rules / timeout-any-staff-reply / timeout-admin-group-push 链一并归档）
