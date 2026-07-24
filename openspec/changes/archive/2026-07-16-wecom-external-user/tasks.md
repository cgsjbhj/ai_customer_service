## 1. 后端 — 外部用户模型与迁移

- [x] 1.1 新建 `backend/app/models/wecom_user.py`，定义 `WecomExternalUser` ORM 模型（表 `wecom_external_users`），字段：`wx_user_id`（String，唯一索引）、`user_type`（Integer）、`group_name`（String）、`name`（String）、`group_id`（Integer，默认 0）、`join_time`（BigInteger，13 位毫秒）；继承 `Base` 获得主键/时间戳/`is_deleted`。带项目注释头 + Sphinx docstring。
- [x] 1.2 在 `backend/app/models/__init__.py` 导入 `WecomExternalUser` 并加入 `__all__`（否则 autogenerate 漏表）。
- [x] 1.3 生成 Alembic 迁移脚本：`cd backend && .venv/bin/python3 -m alembic revision --autogenerate -m "add wecom_external_users table"`，检查迁移含建表 + `wx_user_id` 唯一索引。
- [x] 1.4 执行迁移 `cd backend && .venv/bin/python3 -m alembic upgrade head`，确认表创建成功。

## 2. 后端 — Repository 层

- [x] 2.1 新建 `backend/app/repositories/wecom_user.py`，定义 `WecomExternalUserRepository(BaseRepository[WecomExternalUser])`。
- [x] 2.2 实现 `batch_get_by_wx_user_ids(wx_user_ids: List[str]) -> Dict[str, WecomExternalUser]`：`WHERE wx_user_id IN (...)` 批量查表（经 `ActiveQuery` 过滤逻辑删除），返回 `wx_user_id → 实例` 映射。
- [x] 2.3 实现 `bulk_upsert_from_group(roomid: str, group_name: str, members: List[Dict], target_userid: str) -> Dict[str, WecomExternalUser]`：先批量查表中已存在的 `wx_user_id`（经 `ActiveQuery` 过滤逻辑删除），**已存在的跳过、不更新任何字段**；仅对不存在的成员 INSERT，user_type 按机器人优先映射（`userid == target_userid`→1，member.type=1→2，member.type=2→3，其他→4），`join_time` 秒×1000 转毫秒，`group_id=0`。返回 `wx_user_id → 实例` 映射（含已存在与新插入）。
- [x] 2.4 实现 `ensure_placeholder(wx_user_id: str) -> WecomExternalUser`：兜底插入 `user_type=4`、`name=wx_user_id` 的占位记录（若已存在则返回现有，不更新）。
- [x] 2.5 实现 `list_paginated(page, page_size, user_type=None, name=None, group_name=None, group_id=None) -> Tuple[List, int]`：分页查询，`user_type`/`group_id` 精确，`name`/`group_name` ILIKE 模糊，按 `id.desc()` 排序，返回 (列表, total)。
- [x] 2.6 编辑/删除复用 `BaseRepository.update`/`delete`（逻辑删除），无需额外方法。

## 3. 后端 — Schema / Service / Endpoint

- [x] 3.1 新建 `backend/app/schemas/wecom_user.py`：`WecomUserItem`（CSTBaseModel，含 id/wx_user_id/user_type/group_name/name/group_id/join_time/created_at/updated_at，`from_attributes=True`）、`WecomUserListRequest`（page/page_size/user_type?/name?/group_name?/group_id?）、`WecomUserUpdateRequest`（id 必填，user_type?/name?/group_id? 可选，**不含** wx_user_id/group_name/join_time）、`DeleteRequest`（复用 knowledge 的或新建，含 id）。
- [x] 3.2 新建 `backend/app/services/wecom_user_service.py`：`list_wecom_users`、`update_wecom_user`（记录不存在抛 `AppException(ErrorCode.NOT_FOUND)`，仅改 user_type/name/group_id）、`delete_wecom_user`（逻辑删除，不存在抛 NOT_FOUND）。全部带 Sphinx docstring + 类型注解（typing 包类型）。
- [x] 3.3 新建 `backend/app/api/endpoints/wecom_user.py`，定义 `router = APIRouter(tags=["wecom-user"])`，三个 POST 端点：`/wecom-user/list`（`PageResponse[WecomUserItem]`）、`/wecom-user/update`（`ApiResponse[WecomUserItem]`）、`/wecom-user/delete`（`ApiResponse[None]`）。均 `Depends(get_db)` + `Depends(get_current_user)`，参数解析后调 service，不写业务逻辑。
- [x] 3.4 在 `backend/app/api/router.py` 顶部 import `wecom_user` 并 `router.include_router(wecom_user.router)`。

## 4. 后端 — 采集链路改写（sender_type 整数化 + 整群补录）

- [x] 4.1 在 `backend/scheduler/chat_sync/fetcher.py` 的 `ChatFetcher.__init__` 注入 `AsyncSession`（或 `WecomExternalUserRepository`），存为 `self._user_repo`。`sync_task.py` 创建 fetcher 时传入已有的 `session`（同一事务）。
- [x] 4.2 新增方法 `_resolve_senders(msgs: List[Dict]) -> Dict[str, Tuple[str, int]]`：收集本批次所有 `from_user`，调 `WecomExternalUserRepository.batch_get_by_wx_user_ids` 批量查表；未命中的按 `roomid` 分组，逐 roomid 调 `self._api.get_group_detail(roomid, need_name=1)`（同 roomid 只调一次，复用 `_known_roomids` 缓存或单独 roomid→detail 缓存），调 `bulk_upsert_from_group(roomid, group_name, members, target_userid=self._target_userid)` 整群入库（机器人优先映射在入库时即生效）；仍找不到的 from 调 `ensure_placeholder` 兜底。返回 `wx_user_id → (name, user_type)` 映射。API 异常时该 roomid 的未命中 from 跳过（映射里留 (userid, 4)）。
- [x] 4.3 在 `fetch_day` 的 `_ensure_known_rooms` 之后、`_group_by_date` 之前调用 `_resolve_senders(all_decrypted)`，得到 sender 映射，传入 `_group_by_date`。
- [x] 4.4 修改 `_group_by_date` 中 `formatted["sender_type"] = ...` 行（fetcher.py:265）：删除旧的 `"bot" if ... else "user"` 字符串判定，改为：
  - 机器人优先：`from_user == self._target_userid` → `sender_type=1`，`from` = 映射里该 userid 的 name 或 `_target_userid` 原值
  - 否则查 sender 映射 → `sender_type` = 映射 user_type，`from` = 映射 name
  - 映射缺失（极端）→ `sender_type=4`，`from` = userid 原值
  - 同时保留 `formatted["from_user"]` 不变，新增 `formatted["from"]`。
- [x] 4.5 确认 `persister.py` 无需改动（透传 `messages_json`，新字段自动随 JSON 写入）。
- [x] 4.6 确认 `sync_task.py` 仅在构造 `ChatFetcher` 时多传 `session` 参数，其余编排不变。

## 5. 后端 — 测试

- [x] 5.1 新建 `backend/tests/unit/test_wecom_user_repository.py`：`batch_get_by_wx_user_ids` 批量查询（命中/未命中/逻辑删除过滤）、`bulk_upsert_from_group`（企微 type 映射 1→2/2→3、已存在跳过不覆盖、join_time 秒×1000）、`ensure_placeholder`（兜底 type=4/name=userid）、`list_paginated`（user_type 精确/name 模糊/group_id 精确/分页）。
- [x] 5.2 新建 `backend/tests/unit/test_fetcher_sender_resolve.py`：`_resolve_senders` 命中表不调 API、未命中整群补录、同 roomid 只调一次 `get_group_detail`、API 异常兜底 type=4、机器人优先于 member.type 映射。
- [x] 5.3 补充 `test_fetcher_group_by_date`（或现有 chat_sync 测试）：`from_user == target_userid` → `sender_type=1`；命中表 type=2 → `sender_type=2`、`from`=name；未命中补录失败 → `sender_type=4`、`from`=userid；`from_user` 保留原始 userid；roomid 未知/msgtype 非法 → 丢弃无 sender_type。
- [x] 5.4 新建 `backend/tests/integration/test_wecom_user_api.py`：`/wecom-user/list`（按 user_type/name 过滤、分页、逻辑删除过滤）、`/wecom-user/update`（正常更新、不存在 NOT_FOUND、不可改字段被忽略）、`/wecom-user/delete`（逻辑删除成功、不存在 NOT_FOUND）。用 `db_session` fixture 事务回滚。
- [x] 5.5 执行 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=40`，全量通过且覆盖率达标；失败则修复后重跑。

## 6. 前端 — API 模块与页面

- [x] 6.1 新建 `frontend/src/api/modules/wecom-user.ts`：定义 `WecomUserItem`/`WecomUserListParams`/`WecomUserUpdate`/`DeleteReq` 接口，导出 `listWecomUsers`/`updateWecomUser`/`deleteWecomUser` 三个函数，走 `@/api/request` 统一 Axios 实例（POST，自动解包 `data`）。
- [x] 6.2 新建 `frontend/src/views/wecom-users/WecomUserView.vue`：搜索区（用户类型 NSelect 1-4 + 用户名称 NInput + 搜索按钮）、NDataTable（列：id/wx_user_id/用户类型 Tag/名称/群名称/租户ID/加入时间/操作）、操作列（编辑 NButton + 删除 NPopconfirm）、编辑 NModal（仅 user_type/name/group_id 三字段）、传统分页（page/page_size，支持跳页，显示 total）。参考 `KnowledgeView.vue` 的结构与 Naive UI 用法。
- [x] 6.3 用户类型 Tag 渲染：1=机器人(warning)、2=员工(info)、3=客户(success)、4=未知(default)，下拉选项同理。
- [x] 6.4 加入时间 `join_time`（13 位毫秒）格式化为 `yyyy-MM-dd HH:mm:ss`（复用 KnowledgeView 的 formatTime 逻辑或抽到 composable）。

## 7. 前端 — 路由与菜单

- [x] 7.1 在 `frontend/src/router/index.ts` 的 DefaultLayout children 中，"会话挖掘"分组下、`knowledge` 路由之后新增 `{ path: 'wecom-users', name: 'wecom-users', meta: { title: '外部用户' }, component: () => import('@/views/wecom-users/WecomUserView.vue') }`。
- [x] 7.2 在 `frontend/src/layouts/DefaultLayout.vue` 的 `menuOptions` 中，"会话挖掘"子菜单 `knowledge` 之后新增 `{ label: '外部用户', key: 'wecom-users', icon: renderIcon(<某 vicons 图标>) }`（如 `TeamOutlined` 或 `UserOutlined`，确认 `@vicons/antd` 已有该图标）。

## 8. 前端 — 测试

- [x] 8.1 新建 `frontend/tests/unit/wecom-user.spec.ts`：mock axios，验证 `listWecomUsers`/`updateWecomUser`/`deleteWecomUser` 调用正确的 POST 路径与参数、自动解包 `data`、非零 code 抛错。
- [x] 8.2 执行 `cd frontend && export PATH="/Users/jiso/.nvm/versions/node/v22.21.1/bin:$PATH" && npx vitest run`，全量通过；失败则修复后重跑。

## 9. 代码质量与收尾

- [x] 9.1 后端：`cd backend && ruff format .` 格式化新增/修改文件。
- [x] 9.2 后端：`cd backend && ruff check .` 静态检查，确保无错误无警告（line-length 120，不开 UP，保留 typing.Optional/List）。
- [x] 9.3 前端：`cd frontend && npx prettier --write src/api/modules/wecom-user.ts src/views/wecom-users/WecomUserView.vue src/router/index.ts src/layouts/DefaultLayout.vue`。
- [x] 9.4 前端：`cd frontend && npx eslint .` 静态检查，确保无错误无警告。
- [x] 9.5 按 `/Users/jiso/.claude/skills/python3-standards/SKILL.md` 与 `/Users/jiso/.claude/skills/vue-standards/SKILL.md` 复核新增代码：注释头、Sphinx docstring、typing 类型注解、Vue `<script setup>` 规范。
- [x] 9.6 确认未跨界：后端改动全在 `/backend`，前端改动全在 `/frontend`。
- [x] 9.7 `openspec status --change "wecom-external-user"` 确认变更完整（isComplete=true），准备 `/opsx:apply`。
