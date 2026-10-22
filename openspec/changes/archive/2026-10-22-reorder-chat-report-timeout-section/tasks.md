## 1. 后端分享页模块顺序调整

- [x] 1.1 调整 `backend/app/services/chat_report_share_html.py`：`_SECTION_RENDERERS` 顺序改为 overview → staff → group_reply → timeout → 其余不变，标题重编号（staff→二、group_reply→三、timeout→四），并同步 `_section_timeout` / `_section_staff` / `_section_group_reply` 文档字符串中的「模块N」编号引用；以全局检索「模块二/模块三/模块四」确认无遗漏
- [x] 1.2 递增 `backend/app/services/chat_report_share_service.py` 的 `_RENDER_VERSION` 至 3（渲染逻辑变更，旧分享缓存自动失效重渲染）
- [x] 1.3 更新 `backend/tests/unit/test_chat_report_share_html.py`：`_SECTION_TITLES` 同步重排；`test_first_non_empty_section_is_the_expanded_one` 断言改为「二、员工时效分布（独占 / 共享双轨）」；`test_full_context_renders_all_sections` 增加标题按新顺序出现的 `doc.index` 递增断言
- [x] 1.4 运行 `cd backend && .venv/bin/python3 -m pytest` 全量通过

## 2. 前端报告页模块顺序调整

- [x] 2.1 调整 `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：超时会话折叠区块移至员工群回复统计区块之后，标题重编号（staff→「二、员工时效分布（独占 / 共享双轨）」、groupReply→「三、员工群回复统计（全群口径）」、timeout→「四、超时会话清单（按超时阈值）」），同步区块上方注释编号
- [x] 2.2 运行 `cd frontend && npx vitest run` 全量通过（现有单测按模块 name 断言，预期不需改动）
