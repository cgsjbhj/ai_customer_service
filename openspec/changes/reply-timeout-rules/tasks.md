# Tasks

> 后端：`cd backend && .venv/Scripts/python.exe -m pytest`（全量门槛含覆盖率 ≥70%）；前端：`cd frontend && npx vitest run`。git 提交由用户操作。
> **归档顺序**：reply-timeout-reminder → console-push-config → binding-auto-sync → 本变更。

## 1. 规则引擎与配置

- [x] 1.1 `reply_timeout_rules.py`：resolve_tiers/is_whitelisted/min_threshold_ms 纯函数；单测 11 例（同群不同档/默认回落/关键词限定/时段外/通知替代/最小档/白名单预置+自定义）
- [x] 1.2 配置键 + get/save（结构/在职/阈值/白名单模式校验整体拒绝）；集成测试 4 例

## 2. 状态机 v2 与消费侧

- [x] 2.1 `reply_timeout_scan_v2.lua` + `ReplyTimeoutStateV2`（ru 列表返回/rall 跳过/mark 单命令；修复 Lua HKEYS pattern 陷阱改 HGETALL 过滤）；行为级测试 12/12（v1 9 例回归 + v2 分档/全员完/最小档窗口）
- [x] 2.2 白名单进处理器（仅拦开回合, 消费者构造时读配置传入）；处理器回归 9/9
- [x] 2.3 有效回复闭合时 pending_reply 事件回填 replied+时间（FakeDb async execute 测试基建）

## 3. 提醒链路升级与事件落库

- [x] 3.1 `ReplyTimeoutEvent` 模型（BigInteger first_at）+ 迁移 `f0a1b2c3d4e5` + 注册；提醒 insert/闭合 UPDATE 均接线
- [x] 3.2 `route_and_push_v2`：按人判档→到点未提醒者推送（按通知对象聚合, 文案附规则名）→ ru 标记→全员完 rall→事件落库；单测：分档先后/已提醒跳过/事件成对 2 例 + 旧 9 例回归
- [x] 3.3 scanner：读规则集→min_threshold 扫描 v2→v2 路由→commit；任务单测 3 例更新（开关/扫描推送/空转）
- [x] 3.4 `/reply-timeout/events`（群名摘要模糊/负责人/状态筛选分页）+ 路由注册

## 4. 前端

- [x] 4.1 控制中心超时提醒卡新增「分档规则与白名单」抽屉（规则行：名称/负责人多选/阈值/关键词 + 白名单词/模式行）；tsc 0
- [x] 4.2 新页面「超时记录」（群名摘要/负责人/状态筛选 + 规则列 + 已回复/未回复标签 + 骨架首载 + 路由/导航）；tsc 0

## 5. 验证与上线

- [ ] 5.1 后端全量 ≥70% + 前端 vitest + vue-tsc + build 全绿
- [ ] 5.2 本地 E2E：双档规则（5min/10min 两人）→ 5min 提醒甲 → 10min 提醒乙 → 回复闭合回填事件 → 记录页可见；白名单消息零回合
- [ ] 5.3 上线（默认关）：绑定审核页清账后开启；观察 1-2 天记录页事件与实际推送核对；文档 `gm-kb/design/reply_timeout_rules/`
