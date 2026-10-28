# Tasks

> 测试命令（本机 Windows）：`cd backend && .venv/Scripts/python.exe -m pytest ...`。新文件带项目注释头、Sphinx 文档字符串、typing 注解（见 backend/CLAUDE.md）。前端改动跑 `cd frontend && npx vitest run`。
> **git 约束：本会话不执行 commit/push 等 git 写操作，提交由用户操作。**

## 1. 数据模型与迁移

- [x] 1.1 新建 `RoomBinding` 模型（roomid + target_type ∈ {staff, department} + target_id，唯一约束 (roomid, target_type, target_id)，逻辑删）并在 `models/__init__.py` 注册；alembic 迁移建表；验证：迁移可执行且 `pytest tests/unit/test_room_binding_repository.py` 通过
- [x] 1.2 幂等迁移脚本（scripts/ 下，可重放）：owner 隐式组 → 单人绑定；显式组 → 成员×群逐一绑定；唯一键冲突跳过；回填 `Room.owner` 派生快照（仅单人绑定时）；输出对账（各来源行数/总绑定群数/并集 diff 样例）；验证：单测覆盖「重放第二次新增 0 行 / 隐式组与显式组来源分别转化 / owner 快照回填规则」

## 2. 解析切源与报告

- [x] 2.1 `RoomBindingRepository.resolve_responders(roomids)`：批量查绑定 → 员工直取 wx_user_id、部门 JOIN staffs 在职展开 → 按群并集；负责模式派生（1 人=exclusive，≥2 或含部门=shared）；验证：单测覆盖单人/多人/部门/混绑/部门成员变动实时生效五场景
- [x] 2.2 `config.BINDING_SOURCE: str = "unified"`（可选 legacy）；`map_roomid_to_bound_responders` 按开关分派新/旧 resolver，旧路径不删；验证：单测覆盖两源分派与 legacy 回退行为一致
- [x] 2.3 报告新增「未绑定活跃群清单」（报告期有消息但无绑定的群：群名+消息数，入报告 JSON 新字段，不阻断生成）；归因快照字段兼容（值班时段停止写入）；验证：单测覆盖清单输出/全绑定为空/报告不阻断
- [x] 2.4 适配既有报告测试（binding 相关 fixture/mock 切新源），全量 `tests/` 相关文件通过

## 3. 接口（后端）

- [x] 3.1 rooms 模块新增绑定管理接口：保存（按群全量替换，员工/部门混合，校验存在性）、查询（含部门展开成员预览）、清空；POST + 统一响应 + 认证；验证：`tests/integration/` 正向+非法目标+替换语义
- [x] 3.2 旧 binding-groups 接口只读化：list/get 保留，save/delete 返回业务错误；`bind_owner` 停止维护隐式组、改为写绑定行并派生 owner 快照；验证：集成测试断言旧写接口拒绝、绑定入口单源

## 4. 前端

- [x] 4.1 rooms 群绑定页改造：员工/部门混合多选（部门带成员预览）、全量替换保存、行内变更反馈；动效标准落地（过渡 150–250ms 统一缓动、列表增删 `<TransitionGroup>`、加载骨架屏、弹窗/抽屉开合过渡）；验证：`npx vitest run` 新增组件测试（渲染/保存回调/动效类存在）通过
- [x] 4.2 移除共享组页面：`binding-groups` 路由、导航入口、`BindingGroupsView` 删除，直访重定向群管理；相关 API 模块清理；验证：vitest 全量 + 构建通过、无死引用

## 5. 集成验证

- [x] 5.1 后端全量测试 + 覆盖率 ≥70%：`cd backend && .venv/Scripts/python.exe -m pytest --cov=app --cov-fail-under=70`（1176 passed / 84.87%）；前端 `npx vitest run` 全绿（125 passed，vue-tsc/build 通过）
- [x] 5.2 迁移演练（本地测试库）：单测跑迁移脚本两次断言幂等（重放新增 0 行 + 软删行复活，`tests/unit/test_migrate_room_bindings.py`）；legacy/unified 双源分派行为一致性已由单测覆盖；真实数据双源对账归并至 5.3 部署窗口执行（本地 .env 指向生产库，脚本禁止本地直跑）
- [ ] 5.3 部署后验证（2026-10-22 已部署 + 部署窗口幂等重放 inserted=0，窗口期零漂移）：次日报告含未绑定活跃群清单；抽样群绑定口径回复群数回升（对账基线：AI 组承认率 4.8%）；legacy/unified 同日报告 diff 无解析异常；发布说明标注口径跳变（git 提交/MR 由用户操作）
