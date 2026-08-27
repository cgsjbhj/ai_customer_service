# 员工群回复统计按部门分组展示

## Why

报告模块四「员工群回复统计（全群口径）」目前是一张全员总表：管理层无法直接看清各团队（如交付服务组、售后技术支持组）各自的回复覆盖与消息量，需自行肉眼筛人。模块三「员工时效分布」已按部门分表，模块四缺少同维度的分组视图，两个模块口径展示不对齐。

## What Changes

- **聚合层补充部门字段**：`_aggregate_group_reply_stats` 为每个回复人聚合 `department_id` / `department_name`。来源为归责事件已冗余的部门快照（生成时刻员工主数据的所属部门，与员工时效口径一致）；未匹配到员工的回复人部门为空。
- **存储与接口扩展（非破坏性）**：`group_reply_stats_json` 单项结构与 `POST /chat-analysis-report/group-reply-stats` 响应项均新增 `department_id`、`department_name` 两字段，仍返回扁平 `items` 列表（分组在渲染端完成）；旧报告 JSON 无这两字段，渲染端按"未分组"回退。
- **前端模块四按部门分表**：按 `department_name` 分组，每组一张表（企微id / 员工名 / 回复量（群） / 发送消息总数），组内保持回复量（群）降序；部门顺序按 `department_id` 升序，无部门回复人归入末尾「未分配部门」表；全部无部门信息（历史数据）时回退现有单张总表。
- **分享 HTML 同步分组**：`_section_group_reply` 按同样规则分表渲染（复用既有 `_dept_title`），分享页与页面模块四对齐。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `staff-group-reply-stats`：统计结果新增部门维度（聚合携带部门快照、接口返回部门字段、页面与分享页按部门分表展示）

## Impact

- **后端**：`app/services/chat_analysis_report.py`（`_aggregate_group_reply_stats` 增加部门聚合，改为实例方法以复用 `_map_department_names`）、`app/schemas/chat_analysis_report.py`（`GroupReplyStatsItem` 扩展两字段）、`app/services/chat_report_share_html.py`（`_section_group_reply` 分组渲染）；repository / 端点 / models / alembic 无需改动（JSON 列 payload 扩展）。
- **前端**：`frontend/src/api/modules/chat-analysis-report.ts`（`GroupReplyStatsItem` 类型扩展）、`frontend/src/views/chat-analysis/ChatAnalysisView.vue`（模块四分表渲染）。
- **依赖/迁移**：无新增依赖，无 DB 迁移。
- **测试**：后端 pytest（聚合部门字段单测、端点集成断言、分享 HTML 分组渲染单测）、前端 vitest（模块四分组展示与历史数据回退）。
