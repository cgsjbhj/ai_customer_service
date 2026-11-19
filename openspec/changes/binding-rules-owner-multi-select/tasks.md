# Tasks

## 1. 后端引擎：范围命中判定

- [x] 1.1 `reply_timeout_rules.py` 新增 `_scope_hit(rule, room_name, bound_staff)`（关键词多选 ∪ 负责人，均空=全部群，缺 `room_keywords` 时按 `[room_keyword]` 兼容），`resolve_tiers` / `resolve_duty` 接入；`resolve_duty` 增加 `bound_staff` 参数并同步修改 `reply_timeout_remind.py` 调用点（全局检索 `resolve_duty` 确认无遗漏）。验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_reply_timeout_rules.py -v` 通过
- [x] 1.2 扩展 `tests/unit/test_reply_timeout_rules.py`：多关键词任一命中、负责人名下群全部命中、关键词∪负责人并集、均空命中全部、未绑定群不因负责人命中、旧单值 `room_keyword` 兼容解析。验证：同上全绿（27 passed）

## 2. 后端保存：校验与归一

- [x] 2.1 `system_config_service.py` `save_timeout_rules`：校验 `room_keywords`（strip 非空字符串，非法整体拒绝）与 `owner_wx_ids`（并入在职校验）；归一合并新旧关键词去空去重、写 `room_keywords` 并回写 `room_keyword=首关键词`。验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_system_config_service.py -v` 通过
- [x] 2.2 扩展 `tests/unit/test_system_config_service.py`：owner 离职整体拒绝、非法关键词整体拒绝、保存归一去重与 legacy 回写。验证：同上全绿（15 passed）

## 3. 前端：类型、归一与抽屉控件

- [x] 3.1 `reply-timeout.ts`：`TimeoutRule` 增加 `room_keywords`/`owner_wx_ids`；导出纯函数 `normalizeTimeoutRule`（旧 `room_keyword` 读入归一，集合字段独立拷贝），`ConsoleView.loadTr` 接入。验证：`cd frontend && npx vitest run tests/unit/reply-timeout.spec.ts` 通过（新增该测试文件覆盖归一分支；含 ConsoleView.spec 回归 12 passed）
- [x] 3.2 `ConsoleView.vue` 规则卡新增范围绑定行：群名关键词 `n-select multiple filterable tag`（群名候选）、群负责人 `n-select multiple filterable`（staffOptions）；更新抽屉说明文案为并集语义。验证：`npx vue-tsc --noEmit` 无错误（手动抽屉确认留待用户验收）
- [x] 3.3 前端全量回归：`cd frontend && npx vitest run` 全绿（26 文件 / 181 tests passed；4 个 unhandled rejection 为既有 BindingSyncReviewView.spec 未 mock /staff/list 的噪音, 与本变更无关）

## 4. 整体回归与收尾

- [ ] 4.1 后端全量：`cd backend && .venv/Scripts/python.exe -m pytest`（已知既有失败 `test_deferred_returns_placeholder` 为 webhook 白名单漏 patch，与本变更无关，报告中注明）；新增/改动文件跑 `ruff format` 与 `ruff check`
- [x] 4.2 对照 spec delta 复核：`npx -y @fission-ai/openspec validate binding-rules-owner-multi-select` 通过，且三个 Scenario 语义（旧格式解析/保存归一/并集命中）均有对应测试（映射：test_legacy_single_keyword_compat / test_scope_saved_and_normalized / test_keywords_union_owners 等, 见测试报告）

## Workflow follow-up

- 全部通过后输出测试报告，提示用户归档（/opsx:archive）
- 提交由用户执行（git 只读约束）
