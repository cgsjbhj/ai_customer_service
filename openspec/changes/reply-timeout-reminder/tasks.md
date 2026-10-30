# Tasks

> 后端测试：`cd backend && .venv/Scripts/python.exe -m pytest`（全量门槛含覆盖率 ≥70%）；前端：`cd frontend && npx vitest run`。Lua 脚本测试沿用既有真实 Redis 模式。git 提交由用户操作。

## 1. 状态机与配置基础设施

- [x] 1.1 回合状态机 Lua：`reply_timeout_turn.lua`（customer/close 双操作 + 墓碑去重 + EXPIRE）与 `reply_timeout_scan.lua`（取超时 + 原子置 reminded + 无 hash 成员自愈）+ `ReplyTimeoutState` 服务门面；行为级测试 10 例全绿（`tests/integration/test_reply_timeout_lua.py`，沿用 webhook_session.lua 的真实 Redis 测试先例，故放 integration 而非任务原写的 unit）
- [x] 1.2 `SystemConfig` 模型 + `models/__init__` 注册（含 `__all__`）+ alembic `d9e0f1a2b3c4`（活跃键部分唯一索引）；`SystemConfigRepository`（get_value 默认回落 / upsert 含软删行复活+flush）/`SystemConfigService`（超时配置项类型化封装 + 值域校验 60-3600）；单测 6 例全绿 + ruff clean

## 2. 消费者实装

- [x] 2.1 消息分类器 `app/services/reply_timeout_processor.py`：事件自带 sender_type（fetcher 已标注 1机器人/2员工/3客户/4未知），无需再查 wecom_users——分类器薄化为时序遍历 + 绑定并集判定；单测 9 例（四分类/乱序/幂等重放/非文本摘要回退）全绿
- [x] 2.2 `ChatIncrementalConsumer` 实装：契约校验保留 + `_build_processor` 注入点 + 处理器驱动回合 Lua（绑定解析只读不写）；既有消费者测试改造为替身注入（隔离真 Redis/DB 的事件循环陷阱），15 例全绿

## 3. 扫描与推送

- [x] 3.1 `scheduler/reply_timeout/scan_task.py`（interval 1 分钟，已注册 `_TASK_MODULES`）：每轮现读动态配置（关→空转）→ scan Lua 原子取超时 → `route_and_push` 路由聚合 → `WecomAppClient.send_markdown(to_user=[wx])` 逐人推送（失败不中断）；无绑定群跳过计数与报告治理口径对齐
- [x] 3.2 单测 9 例（单人/多人全员/多群聚合成一条/无绑定跳过/推送失败继续他人/文案行/扫描开关三门控）+ 调度注册回归（test_scheduler 24 绿）

## 4. 接口与前端控制中心

- [x] 4.1 POST `/system-configs/get` + `/system-configs/reply-timeout/get|save`（认证 + 阈值 60-3600 校验 + 变更人落库 + 统一响应）；集成测试 4 例全绿（默认回落/往返/越界拒绝/通用读 null）
- [x] 4.2 前端控制中心页 `ConsoleView`（开关 + 阈值 60-3600 步进 60 + 保存即时反馈 + 群绑定/员工入口聚合，motion-stagger 级联）+ 路由 `console` + 导航（ControlOutlined）；vitest 3 例全绿

## 5. 验证与收口

- [x] 5.1 后端全量 `pytest --cov=app --cov-fail-under=70`：**1214 passed / 85.13%**（53min 零失败，新增 38 例）；前端 `vitest run` 141 全绿（20 文件）+ `vue-tsc --noEmit` exit 0 + `vite build` exit 0（7.26s）
- [x] 5.2 本地 E2E 冒烟（半自动，真 Redis 全链 + 假推送通道）：客户消息开回合 → 超时扫描 → 按人聚合推送（16 分钟等待/群名/摘要）→ 同回合二次扫描为空（单次提醒）→ 机器人回复闭合（零推送）——5 步全过（真企微 HTTP 推送留部署后验证环境实测，避免向真实员工发消息）
- [x] 5.3 技术文档 `gm-kb/design/reply_timeout_reminder/超时回复提醒_技术设计方案.md`（需求口径/架构图/关键设计/风险/部署清单/验证记录）；部署清单含 alembic + 默认关 + 控制中心开启步骤 + 回退开关

## 6. 生产修复（2026-10-28 上线后发现）

- [ ] 6.1 **推送群名实时化**（因果已修正：rooms 表才是陈旧侧，事件名较新）：修复 = `route_and_push` 推送前按 roomid 批量查 rooms 最新群名（回合 hash 名兜底）+ 依赖 `binding-auto-sync` D1 双通道群名回流让 rooms 保真——两者落地后推送名/事件名/主数据三方收敛；单测补「改名后推送显示新名」场景
- [ ] 5.3 技术文档 `gm-kb/design/reply_timeout_reminder/`；移交部署清单（alembic + 默认关 + 控制中心开启步骤 + 回退开关）
