# 实现任务清单

## 1. 依赖与配置

- [x] 1.1 `backend/pyproject.toml` 新增依赖 `markdown>=3.5` 并 `uv lock` / 安装，验证 `.venv/bin/python -c "import markdown; print(markdown.__version__)"` 成功
- [x] 1.2 `app/core/config.py` 新增 `REPORT_SHARE_TOKEN_TTL_DAYS: int = 30` 与 `REPORT_SHARE_AUTO_PUSH: bool = False`，`.env.example` 同步注释说明；`deploy/kubernetes/release/configmap.yaml` 补 `REPORT_SHARE_AUTO_PUSH: "false"`，验证 `pytest tests/unit -k config` 通过

## 2. 数据模型与迁移（员工群回复统计）

- [x] 2.1 `app/models/chat_analysis_report.py` 新增 `group_reply_stats_json`（JSONB 可空）列，`app/models/__init__.py` 无需改动（模型已注册），验证 alembic autogenerate 能识别新列
- [x] 2.2 生成 alembic 迁移并执行 `alembic upgrade head`，验证 `\d chat_analysis_report` 含新列

## 3. 群回复统计聚合与查询（后端）

- [x] 3.1 `ChatAnalysisReportService` 新增 `_aggregate_group_reply_stats(events, message_count_by_wx, groups_raw)`（D1 口径：去重群数、消息量、姓名三级兜底、降序），`process_slot` 第 4 步调用并写回 `report.group_reply_stats_json`，验证 `tests/unit/test_chat_analysis_report_service.py` 新增单测通过（跨群去重、未绑定群计入、未回复不出现、姓名兜底、降序）
- [x] 3.2 `ChatAnalysisReportRepository` 新增 `get_group_reply_stats(report_date, time_slot)`（报告不存在返回空列表），schemas 新增响应模型，验证 repository 单测通过
- [x] 3.3 `app/api/endpoints/chat_analysis_report.py` 新增 `POST /chat-analysis-report/group-reply-stats`，验证集成测试通过（正常返回四列 + 报告不存在返回空列表）

## 4. 分享服务（后端核心）

- [x] 4.1 新增 `app/services/chat_report_share_service.py`：token 生成（`secrets.token_urlsafe(32)`）、Python-Markdown 渲染独立 HTML（tables/fenced_code 扩展 + 内联 CSS 骨架）、COS key `ai-customer-service/chat-analysis-report/{date}/{slot}/{token}.html`，验证渲染单测通过（markdown 表格转 HTML table、CSS 内联、UTF-8 中文正常）
- [x] 4.2 ShareService 实现 `create_or_reuse(date, slot)`：Redis `share:report:{date}:{slot}` 命中即复用；否则 COS 上传 → `file_record` 登记（D4：`ref_count=1`/`upload_source=3`/`upload_status=3`/`file_type="html"`/`business_module="chat-analysis-report"`，不 md5 去重）→ 写 Redis 双向键（TTL=配置天数），验证单测通过（mock Redis+COS：首次签发、复用不重复上传、file_record 字段断言）
- [x] 4.3 ShareService 实现 `invalidate(date, slot)`：删 Redis 双向键 → 事务内 `decrement_ref_returning` → commit → 事务外 `cleanup_if_zero`；并接入 `process_slot` succeeded 写回处（D7），验证单测通过（旧 token 删除、`cleanup_if_zero` 在事务外调用、无旧分享时无操作）
- [x] 4.4 ShareService 实现 `push(date, slot)`：`create_or_reuse` 后调 `send_markdown_to_configured` 推送含日期/时段/链接的 markdown，推送失败仅 warning 不抛，验证单测通过（mock 推送成功/失败两路径均返回链接）

## 5. 分享端点（后端）

- [x] 5.1 新增 `POST /chat-analysis/share`（登录态）返回分享链接；报告不存在/未成功/markdown 为空返回业务错误，验证集成测试通过
- [x] 5.2 新增 `POST /chat-analysis/share/push`（登录态）签发并推送，返回链接，验证集成测试通过（含推送失败仍返回链接场景）

## 6. 定时任务接入

- [x] 6.1 新增 `backend/scheduler/chat_analysis/share_push_task.py`（`@task` 注册，每日 08:30 Asia/Shanghai）：`REPORT_SHARE_AUTO_PUSH` 开启时，为前一日 `list_succeeded_by_date` 的各时段报告 `create_or_reuse` 签发链接，汇总一条 markdown 推送；无成功报告跳过仅记日志，验证单测通过（开关开/关、无报告跳过、多时段汇总一条消息）
- [x] 6.2 新增 `backend/scheduler/chat_analysis/share_cleanup_task.py`（`@task` 注册）：扫 `business_module='chat-analysis-report'` 且 `created_at < now - REPORT_SHARE_TOKEN_TTL_DAYS` 的 file_record → decrement → 事务外 `cleanup_if_zero`，验证单测通过（过期清理、未过期不动、单行失败不中断）

## 7. 前端

- [x] 7.1 `frontend/src/api/modules/chat-analysis-report.ts` 新增 `getGroupReplyStats` / `shareReport` / `pushReportShare` 三个 API 封装，验证类型检查通过
- [x] 7.2 `ChatAnalysisView.vue` 新增「员工群回复统计」渐进加载模块（四列表格：企微id/员工名/回复量（群）/发送消息总数），验证 `npx vitest run tests/unit/ChatAnalysisView.spec.ts` 通过
- [x] 7.3 报告页新增「分享推送」按钮：调 share/push 端点 → 复制链接到剪贴板 + 成功提示，验证 vitest 用例通过

## 8. 全量验证

- [ ] 8.1 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 全量通过
- [x] 8.2 `cd frontend && npx vitest run` 全量通过
- [x] 8.3 `npx -y @fission-ai/openspec validate add-report-share-and-group-reply-stats --strict` 通过

## 9. 追加调整（2026-08-25 用户反馈）

- [x] 9.1 员工时效分布「发送消息量」改为绑定群口径：新增 `_compute_bound_staff_message_counts`（仅统计员工在其绑定群内的 sender_type=2 消息），员工时效独占/共享双轨改用它；「员工群回复统计（全群口径）」与「未匹配回复人」保持全群口径不变；单测新增绑定群口径用例
- [x] 9.2 报告页栏目重排：超时会话清单移至第二栏（一览图 KPI 之后），员工时效→三、群回复统计→四、行为→五、诉求→六、服务→七、产品→八、咨询量→九；vitest 全量通过
