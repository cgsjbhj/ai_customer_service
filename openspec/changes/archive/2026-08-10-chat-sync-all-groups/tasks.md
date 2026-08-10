## 1. fetcher 核心逻辑改造

- [x] 1.1 `scheduler/chat_sync/fetcher.py` — `_ensure_known_rooms` 语义重构:收集本批所有非空 roomid 全部加入 `_known_roomids`(不再要求"客户群且包含 target_userid");对新 roomid 调 `get_group_detail`,结果(dict 或 `False`)缓存进 `_room_detail_cache`;**异常路径同样缓存 `False`(见 design D5,否则 `_resolve_senders` 会对失败群重复调 API)**,成功时填充 `_room_name_map`;删除 `if group_detail is False: continue` 与"不包含 target_userid 跳过"分支
- [x] 1.2 `scheduler/chat_sync/fetcher.py` — `_group_by_date` 删除 `roomid not in self._known_roomids` 丢弃分支及 `discard["unknown_room"]` 计数;保留 msgtype(text/image)与目标日期过滤;确认单聊(roomid 为空)仍由 `_format` 必填校验拦截
- [x] 1.3 `scheduler/chat_sync/fetcher.py` — `_resolve_senders` 读取 `_room_detail_cache` 时显式处理 `False`:该 roomid 不再调 `get_group_detail`,未命中发送者直接兜底 `(uid, 4)`;移除对 `False` 值 `group_detail.get(...)` 的隐式崩溃路径
- [x] 1.4 `scheduler/chat_sync/fetcher.py` — `sync_all_known_members` 遍历 `_known_roomids` 时,`_room_detail_cache` 或本次调用结果为 `False` 的群直接 `continue`,不写入 `wecom_external_users`
- [x] 1.5 `scheduler/chat_sync/fetcher.py` — 更新 `_known_roomids`("出现过的所有群")、`_room_detail_cache`("get_group_detail 结果,dict 或 False")、`_room_name_map` 注释与相关 docstring,使其反映新语义

## 2. 单元测试更新

- [x] 2.1 `backend/tests/unit/test_chat_sync_fetcher.py` — 将 `TestGroupByDateFiltering.test_unknown_room_message_is_dropped` 改为"非已知群消息仍保留":roomid 不在 `_known_roomids` 时消息进入结果且 `room_name` 为空;新增"非客户群 roomid 消息 sender_type 降级为 4"用例;建议顺带断言"群详情异常的消息仍保留、sender_type 降级为 4"(覆盖 D5 异常缓存语义)
- [x] 2.2 `backend/tests/unit/test_fetcher_sender_resolve.py` — `_make_fetcher` 增加 `_room_detail_cache` 注入;新增用例:某 roomid 缓存为 `False`(非客户群)时 `_resolve_senders` 不调 `get_group_detail`、未命中发送者兜底 `(uid, 4)`;新增 `sync_all_known_members` 跳过缓存为 `False` 群的用例(若该文件含此方法测试则在此补充)
- [x] 2.3 检查 `backend/tests/unit/` 下其他引用 `_known_roomids` 语义或"仅客户群"断言的测试,同步适配

## 3. 规范与校验

- [x] 3.1 执行 `openspec validate chat-sync-all-groups` 确认 change 的 proposal/specs/design/tasks 契约有效

## 4. 全量验证

- [x] 4.1 执行 `cd backend && .venv/bin/python3 -m pytest` 全部通过
- [x] 4.2 执行 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70` 覆盖率达标
