# Tasks

## 1. 后端：入池与词库接口

- [x] 1.1 `SystemConfigService` 新增 `append_filter_word`（strip/非空/`[xxx]` 兜底拒绝/对预置+自定义去重/append `{word, mode:"exact", source:"timeout_record"}`）、`list_filter_words`（preset+custom 全量）、`remove_filter_word`（仅自定义）；单测覆盖：入池幂等、非文本拒绝、删除预置被拒、词库含 source 标记（旧数据缺省兼容）
- [x] 1.2 `app/api/endpoints/reply_timeout_events.py` 挂三个端点（POST/GET/DELETE，统一 `{code,msg,data}` 响应，登录鉴权沿用全局依赖）；补集成测试（登录态下入池→词库可见→重复入池幂等→删除自定义→删除预置被拒）
- [x] 1.3 消费侧联测：入池词条后 `is_whitelisted("是", custom)` 命中（复用既有白名单路径，验证 `pytest tests/unit/test_reply_timeout_rules.py` 通过）

## 2. 前端：记录页勾选 + 词库视图

- [x] 2.1 `reply-timeout.ts` 增加 API 方法；`TimeoutRecordsView.vue` 表格加选择列，勾选即调入池接口（无确认弹窗），成功/已存在/失败分别 toast，已入池行显示标识；vitest：勾选触发入池调用、无弹窗断言、非文本行禁用勾选
- [x] 2.2 页头增加「过滤词库」入口（抽屉）：预置词条只读 tag + 自定义词条（模式/来源/删除按钮）；vitest：词库渲染预置与自定义、删除自定义调用接口、预置无删除按钮

## 3. 集成验证

- [ ] 3.1 后端全量 pytest 通过（Windows: `.venv/Scripts/python.exe -m pytest`）+ 前端 `npx vitest run` 通过
- [ ] 3.2 本地起前后端：记录页勾选一条 excerpt="是" 的事件 → 词库出现该词条 → 控制中心白名单抽屉同步可见（同池验证）→ 删除词条后词库与抽屉同步移除

## Workflow follow-up

- 部署后运营实操沉淀首批噪音词；观察一周提醒量变化（对照 11-13 的 13 条/日基线）
