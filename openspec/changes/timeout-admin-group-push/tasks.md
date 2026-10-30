# Tasks

> 后端：`cd backend && .venv/Scripts/python.exe -m pytest`（全量门槛含覆盖率 ≥70%）；前端：`cd frontend && npx vitest run`。git 提交由用户操作。
> **归档顺序**：reply-timeout-reminder → console-push-config → binding-auto-sync → reply-timeout-rules → 本变更。

## 1. 发送器与配置

- [x] 1.1 `wecom_webhook_client.py`（httpx 懒加载单例/三态 False 不抛/4000 字节截断/close 钩子）；单测 5 例
- [x] 1.2 配置键 + get/save（https 校验/开启时空地址拒绝）+ 接口；ruff clean
- [x] 1.3 规则 JSON 整体存取天然透传 `push_admin_group`（缺省 false 兼容）；`_rule_flag` 查规则标记

## 2. digest 聚合与接线

- [x] 2.1 `route_and_push_v2` 加 admin_config 参数：标记条目收集→`build_admin_digest`→本轮末 `push_admin_digest` 一次发送（失败隔离）；digest 文案/过滤单测 5 例
- [x] 2.2 scanner 读 admin_group 配置传入 v2 路由；摘要含 admin_digest_sent/admin_digest_items；任务单测补 mock

## 3. 前端与验证

- [x] 3.1 控制中心新增「超时提醒·管理群推送」卡（开关 + webhook 密码态输入）；vitest 4/4（含新 API mock）
- [ ] 3.2 后端全量 ≥70% + 前端 vitest + vue-tsc + build 全绿；本地 E2E：标记规则超时 → 负责人个人推送 + 管理群 digest 各一条（双替身验证）→ webhook 失败时个人链路完好
- [ ] 3.3 上线（默认关）：管理后台取 webhook 地址配置 → 开启核对 digest 格式；文档更新 `gm-kb/design/reply_timeout_rules/`（推送通道章节）
