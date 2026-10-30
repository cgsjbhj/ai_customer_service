# Tasks

> 后端：`cd backend && .venv/Scripts/python.exe -m pytest`（全量门槛含覆盖率 ≥70%）；前端：`cd frontend && npx vitest run`。git 提交由用户操作。
> **归档顺序约束**：本变更必须在 `reply-timeout-reminder` 归档之后再归档（system-config 需求文本基于其 ADDED 版本）。

## 1. 配置服务与推送任务

- [x] 1.1 `SystemConfigService` 新增 `report_push.enabled/receivers` 键与 `get_report_push_config()`（回落 env）/`save_report_push()`（接收人逐个在职校验、去重排序、空列表拒绝）；单测 5 例（env 回落/往返/离职拒绝/空拒绝/类型漂移回落）
- [x] 1.2 新增统一推送出口 `app/services/report_push_service.py`（开关跳过/按人直发/标签回落/无接收人跳过 四分支）；`share_push_task`（开关门控改动态配置+出口替换）与 `monthly_report_task` 同步改造；推送服务 4 例 + 两个任务既有测试改造（share 5 例重写 patch 点 / monthly 清参测试改 patch）全绿

## 2. 接口与前端

- [x] 2.1 POST `/system-configs/report-push/get|save`（认证 + 在职校验整体拒绝 + 变更人落库 + 统一响应）；集成测试 3 例全绿（env 回落/幽灵接收人 400 点名/在职种子往返——修掉了误连生产库的查询，改走 db_session 种子）
- [x] 2.2 ConsoleView 新增「报告推送」卡片：开关 + 在职员工多选（filterable，motion-stagger 级联保留）+ 保存即时反馈；vitest 4 例全绿（含推送回显/保存载荷/员工选项来源）

## 3. 验证

- [x] 3.1 后端全量：**1226 passed / 83.82%**（50min 零失败；一次因系统内存被杀后重跑）；前端 `vitest run` 142 全绿 + `vue-tsc` exit 0 + `vite build` exit 0
- [ ] 3.2 生产验证：控制中心配置接收人 → 手动触发一轮推送（或等 08:30）核对收件人与开关；文档更新 `gm-kb/design/reply_timeout_reminder/`（控制中心章节补报告推送）
