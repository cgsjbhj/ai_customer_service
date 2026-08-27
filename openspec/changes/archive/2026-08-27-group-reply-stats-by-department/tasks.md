# 实现任务清单

## 1. 后端聚合层

- [x] 1.1 `app/services/chat_analysis_report.py`：`_aggregate_group_reply_stats` 由 staticmethod 改实例异步方法，`by_wx` entry 增加 `department_id`（首个非空，同 `staff_name` 模式），聚合后收集 dept_ids 调 `_map_department_names` 回填 `department_name`；`process_slot` 调用处改 `await`（`:891`），验证 `tests/unit/test_chat_analysis_report_service.py` 既有群回复统计用例不回归
- [x] 1.2 新增/更新单测：已匹配员工携带 `department_id/department_name`（mock `map_names_by_ids`）、未匹配回复人两字段为空、降序与姓名兜底不回归

## 2. 后端接口层

- [x] 2.1 `app/schemas/chat_analysis_report.py`：`GroupReplyStatsItem` 增加 `department_id: Optional[int] = None`、`department_name: str = ""`，更新 docstring
- [x] 2.2 `tests/integration/test_chat_analysis_report_api.py`：群回复统计端点断言响应项含两新字段；写入无部门字段的旧版 JSON 后请求不报错（历史兼容）

## 3. 分享 HTML

- [x] 3.1 `app/services/chat_report_share_html.py`：`_section_group_reply` 按 D3 规则分组渲染（`_dept_title` + 每部门一张 `_table`，部门id升序、「未分配部门」末尾、全空回退单表）
- [x] 3.2 `tests/unit/test_chat_report_share_html.py`：分组数据渲染多个部门标题与独立表；全空部门回退单表且无分组标题

## 4. 前端

- [x] 4.1 `frontend/src/api/modules/chat-analysis-report.ts`：`GroupReplyStatsItem` 增加 `department_id?: number | null`、`department_name?: string`
- [x] 4.2 `frontend/src/views/chat-analysis/ChatAnalysisView.vue` 模块四：新增分组 computed（D3 规则），模板改 `v-for` 部门表（复用 `.dept-group`/`.dept-title`，每组 `n-data-table` `:pagination="false"`），全空部门回退现有单表
- [x] 4.3 `frontend/tests/unit/ChatAnalysisView.spec.ts`：分组数据渲染多部门表 + 「未分配部门」表；全空部门回退单表

## 5. 全量验证

- [x] 5.1 `cd backend && .venv/bin/python -m pytest --cov=app --cov-fail-under=70` 全量通过
- [x] 5.2 `cd frontend && npx vitest run` 全量通过
- [x] 5.3 `npx -y @fission-ai/openspec validate group-reply-stats-by-department --strict` 通过
