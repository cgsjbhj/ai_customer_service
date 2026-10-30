# Tasks

> 后端：`cd backend && .venv/Scripts/python.exe -m pytest`（全量门槛含覆盖率 ≥70%）；前端：`cd frontend && npx vitest run`。git 提交由用户操作。
> **归档顺序**：reply-timeout-reminder → console-push-config → 本变更。

## 1. 群名回流

- [x] 1.1 `member_sync` 群名回写 rooms（条件 UPDATE 未变化行零命中）；单测 7/7（含改名回写断言 + MagicMock __aenter__ 回指修复）
- [x] 1.2 消费者 `_backflow_room_name`：事件名≠主数据即更新 + 触发 `check_room`（失败回滚隔离不中断消费）+ 消费提交；测试 9/9（改名触发/同名跳过/异常隔离）

## 2. 规则引擎与提案服务

- [x] 2.1 规则引擎：DEFAULT_RULES（4 前缀+5 包含+22 代号）+ infer/detect_unknown 纯函数 + 噪音词表；单测 13/13（交接翻转/变体/半角与cX/多括号首中/未知/幂等/自定义覆盖/多人）
- [x] 2.2 提案模型 + 迁移 `e0f1a2b3c4d5`（pending 部分唯一索引）+ `check_room`/`sync_all`（三档, 提案新建/幂等更新区分计数, auto 走 save_room_bindings 含 owner 快照留痕）；单测 7/7
- [x] 2.3 02:30 全量比对 + 02:35 摘要（查库统计待审/今日 auto + 轻量未知代号扫描, 不重跑比对防重复计数）推送走报告推送通道；已注册 `_TASK_MODULES`

## 3. 接口与规则配置

- [x] 3.1 接口全套：proposals list/decide（同意应用+快照、拒绝留痕、重复决策 400）+ rules get/save（在职校验点名）+ mode/save + status；集成测试 8/8 + 调度注册回归 22/22
- [x] 3.2 （并入 3.1 一并实现与验证：rules get 默认集回落 / save 在职校验点名 400 / mode 值域校验 / status 聚合）

## 4. 前端

- [x] 4.1 新页面「绑定变更审核」（`BindingSyncReviewView` + 路由/导航）：待审列表（新旧名/现绑→推断绑/依据/状态）+ 同意（NPopconfirm 确认即应用）/拒绝 + 待审徽标 + 状态筛选；vitest 3/3
- [x] 4.2 控制中心「绑定自动维护」卡片：模式三档 NRadioGroup（off/review/auto 热生效）+ 待审计数与「去审核」入口；规则维护走接口（v1 无抽屉, 载入默认经 rules/get 默认集返回）；vitest 补 mock 全绿

## 5. 验证与首启

- [x] 5.1 后端全量：**1259 passed / 85.23%**（63min 零失败）；前端 vitest 145 全绿 + vue-tsc 0 + build 0
- [x] 5.2 链路验证以隔离测试套件等价覆盖（引擎 13 + 服务 7 + HTTP 审核链路 8：改名→提案→同意→绑定替换+owner 快照, db_session 回滚零生产污染）；直连生产种子 E2E 被权限拦截且无必要；auto 档直改留痕由服务测试覆盖
- [ ] 5.3 生产首启：部署（review 模式）→ 次日 02:30 首跑 → 审核页核对全量提案（预计 ≈68 处 + 本次交接）→ 批量决策；文档 `gm-kb/design/binding_auto_sync/`
