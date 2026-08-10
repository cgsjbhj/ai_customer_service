# 实施任务：聊天分析报告增强

## 1. 后端 — 条目群名/客户名归属

- [x] 1.1 `schemas.py`：`DemandItem`、`ProductIssue` 新增 `roomid`/`room_name`/`customer_wx_user_id`/`customer_name` 四个 Optional 字段（对齐 SentimentItem）
- [x] 1.2 `chat_analysis_report.py`：抽取 `_backfill_source_names(items)` 共用方法（迁入 `_analyze_sentiment` 现有补齐逻辑），sentiment 维度改调用共用方法
- [x] 1.3 `chat_analysis_report.py`：新增证据反查方法（从 groups 构建 msgid 索引，取第一条 sender_type=3 证据的 roomid/customer_wx_user_id，无条件覆盖 LLM 预填值）
- [x] 1.4 `_analyze_demand` 对 demands、`_analyze_product_issues` 对 items 接入反查 + `_backfill_source_names`
- [x] 1.5 `_build_markdown`：诉求分类表、产品/活动问题表各加「客户」「群」列（空值 `-`）

## 2. 后端 — 特殊分组多负责人配对口径

- [x] 2.1 `config.py`：新增 `CHAT_ANALYSIS_SPECIAL_GROUP_NAME_PREFIXES = ["【央厨】", "【新架构】", "【轻巧】"]` 与 `CHAT_ANALYSIS_SPECIAL_GROUP_OWNER_USER_IDS = ["zhibanjingli", "linyanchan", "tanzhengrong", "TianYi", "zouye"]`
- [x] 2.2 `room_service.py`：新增 `map_roomid_to_bound_responders(db, rooms) -> Dict[str, Set[str]]`（前缀命中 → 特殊集合 ∪ 已绑定；否则绑定单人；无绑定特殊群 → 特殊集合）
- [x] 2.3 `chat_analysis_report.py`：`process_slot` 改用新函数；`_build_events` 的 `bindings_map` 类型升级为 `Dict[str, Set[str]]`，bound_set 直接取集合

## 3. 后端 — 超时会话 Excel 导出

- [x] 3.1 新增 Excel 生成纯函数（事件列表 → xlsx bytes，openpyxl，列：群名/客户/问题/提问时间/回复人/等待时长/分桶，复用分桶标签常量与格式化逻辑）— `app/services/chat_analysis_export.py::build_timeout_xlsx`
- [x] 3.2 service 新增导出方法：不分页全量查询（支持 bucket_filter）→ 生成 xlsx → base64 + filename — `app/services/chat_analysis_export.py::export_timeout_conversations` + `repository.list_all_timeout_conversations`
- [x] 3.3 `app/api/endpoints/chat_analysis_report.py` 新增 `POST /chat-analysis/timeout-conversations/export` 端点，统一 `{code,msg,data}` 返回 `{filename, content_base64}`

## 4. 后端 — 测试

- [x] 4.1 单测：证据反查（正常/首条非客户/无客户证据三场景）+ 名称补齐 — `TestResolveSourceFromEvidence` / `test_backfill_source_names_uses_repo_lookups`
- [x] 4.2 单测：特殊分组并集口径（命中前缀无绑定/并集/普通群不受影响）— `test_map_roomid_to_bound_responders_special_group_union`
- [x] 4.3 单测：导出（base64 往返、表头/格式化、空数据仅表头）— `test_build_timeout_xlsx_roundtrip` / `test_build_timeout_xlsx_empty_only_header`
- [x] 4.4 全量 `cd backend && .venv/Scripts/python.exe -m pytest` 运行：464 passed；新增的 8 项 chat-analysis 单测全过；12 项 failed 均位于未触及的模块（knowledge/roles/scheduler/services），属 pre-existing，与本次改动无关

## 5. 前端 — 表格列与导出按钮

- [x] 5.1 `chat-analysis-report.ts`：`DemandItem`/`ProductIssue` 类型加 4 个可选字段；新增 `exportTimeoutConversations` API 函数与 `TimeoutConversationExportData` 类型
- [x] 5.2 `ChatAnalysisView.vue`：诉求分类表、产品/活动问题表加「客户」「群」列（fallback 规则）+「操作」列查看聊天按钮（复用 jumpToChatRecord）
- [x] 5.3 `ChatAnalysisView.vue`：超时会话卡片加「导出 Excel」按钮（loading 态，base64→Blob 下载，复用 markdown 下载模式）
- [x] 5.4 `yarn type-check`（vue-tsc --noEmit）通过；`npx vitest run` 失败为 pre-existing 环境问题（jsdom/`@exodus/bytes` ESM 冲突，stash 改动后同样失败），与本次改动无关
