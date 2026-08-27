# 技术设计 — 员工群回复统计按部门分组展示

## 1. 背景与目标

现状：模块四「员工群回复统计（全群口径）」由 `_aggregate_group_reply_stats`（`app/services/chat_analysis_report.py:1114`）聚合并整体写入 `report.group_reply_stats_json`，接口 `POST /chat-analysis-report/group-reply-stats` 返回扁平 `items`，前端与分享 HTML 各渲染一张总表。统计项只有 `responder_wx_user_id / staff_name / replied_room_count / message_count`，无部门维度。

目标：统计项补充部门信息，前端模块四与分享页 HTML 按部门分表展示（交付服务组一表、售后技术支持组一表…），与模块三「员工时效分布」的部门分组观感对齐。

非目标：

- 不改聚合口径（全群、去重群数、消息量、姓名三级兜底、降序规则均不变）。
- 不改接口路径与响应外层结构（仍是 `{items: [...]}`）。
- 不做 DB 迁移（JSON 列 payload 扩展）。
- 不回刷历史报告（历史数据靠渲染端回退兼容）。

## 2. 部门数据来源（关键决策）

归责事件表 `chat_analysis_reply_events.department_id` 是**生成时刻从员工主数据取的回复人所属部门快照**（`chat_analysis_report.py:645`），与员工时效分析使用的部门维度完全一致 —— 直接复用，不引入新查询路径。

| 决策点 | 选择 | 理由 |
| --- | --- | --- |
| 部门取自哪里 | 事件冗余的 `department_id` | 免二次查表；快照语义与"员工改名/换部门不影响历史报告"的既有设计一致；与模块三同源，两模块部门口径天然对齐 |
| 同一回复人多个事件部门不同 | 取首个非空 `department_id` | 与现有 `staff_name` 的兜底取法同构；同一时段内同一 wx 对应同一 staff，正常数据不会出现分歧 |
| 部门名称 | `DepartmentRepository.map_names_by_ids` 批量映射 | 既有方法，`_aggregate_staff_timeliness` 已在用；名称同样为生成时刻快照 |
| 未匹配回复人 | `department_id=None` → 「未分配部门」 | 模块三 `unassigned_department_staffs` 同款处理 |

## 3. 总体方案

```
聚合（backend/app/services/chat_analysis_report.py）
  _aggregate_group_reply_stats(events, message_count_by_wx, groups)   # staticmethod → 实例异步方法
    ├─ 既有聚合逻辑不变（by_wx / replied_rooms / staff_name 兜底 / 降序）
    ├─ entry 增加 "department_id"（首个非空，同 staff_name 模式）          ★ 新
    └─ 收集 dept_ids → self._map_department_names(dept_ids) → 填 department_name   ★ 新

接口（backend/app/schemas/chat_analysis_report.py）
  GroupReplyStatsItem 增加 department_id: Optional[int] = None
                        department_name: str = ""
  （旧 JSON 缺字段 → Pydantic 默认值兜底，历史数据天然兼容）

前端（frontend/src/views/chat-analysis/ChatAnalysisView.vue 模块四）
  computed groupReplyGroups:
    ├─ 有任一项 department_id → 按 department_id 分组（升序），每组 {department_name, items}
    ├─ department_id 为空的项归入末尾「未分配部门」组
    └─ 全部为空（历史数据）→ 不分组，渲染现有单表
  模板：v-for 组 → 复用模块三 .dept-group/.dept-title 样式 + 每组一张 n-data-table（pagination=false）

分享页（backend/app/services/chat_report_share_html.py）
  _section_group_reply(items): 分组规则与前端一致，复用 _dept_title + _table
```

## 4. 关键设计点

### D1 `_aggregate_group_reply_stats` 由 staticmethod 改实例异步方法

原因：需要 `self.db` 走 `_map_department_names`。调用点仅 `process_slot` 一处（`:891`），改为 `await self._aggregate_group_reply_stats(...)` 即可。方法签名顺序不变，便于最小 diff。

### D2 分组放渲染端而非存储/接口层

- 存储：`group_reply_stats_json` 保持扁平 items + 每项部门字段。分组结构若入库，历史数据要回刷、且部门增删后旧分组名失效；扁平 + 字段的方案历史数据自动降级（字段缺失 → 未分组）。
- 接口：返回仍为扁平列表。分组是纯展示逻辑，放前端/分享页各自实现（两处规则一致，见 D3），避免接口层做无状态重排。
- 排序：items 全局按回复量（群）降序不变；分组展示时各组内保持该相对顺序（稳定分组，无需组内重排）。

### D3 两处渲染端分组规则严格一致

1. 存在任一 `department_id` 非空的项 → 进入分组模式：
   - 有部门项按 `department_id` 升序分表（与 `_group_staff_by_department` 的排序一致），标题用 `department_name`（空名回退「未命名部门」）；
   - `department_id` 为空项归入末尾「未分配部门」表（无空部门项则不出该表）；
2. 全部项 `department_id` 为空（历史数据）→ 回退单张总表，不渲染任何分组标题。

### D4 兼容性

- 历史报告 JSON：Pydantic 默认值 + 渲染端 `.get` 兜底，读取链路（repository `get_group_reply_stats` → 端点 schema → 前端/分享页）无需分支判断。
- 前端旧类型：`GroupReplyStatsItem` 增加可选字段，不破坏既有引用。

## 5. 测试策略

- **后端单测**（`tests/unit/test_chat_analysis_report_service.py`）：
  - 已匹配员工聚合出 `department_id/department_name`（map_names mock）；
  - 未匹配回复人部门字段为空；
  - 既有用例（跨群去重、降序、姓名兜底）不回归。
- **后端集成**（`tests/integration/test_chat_analysis_report_api.py`）：端点响应项含两新字段；历史 JSON（无字段）不报错。
- **分享 HTML 单测**（`tests/unit/test_chat_report_share_html.py`）：分组模式渲染多个 `_dept_title`；全空部门回退单表无分组标题。
- **前端 vitest**（`frontend/tests/unit/ChatAnalysisView.spec.ts`）：分组数据渲染多张部门表 + 「未分配部门」表；全空部门回退单表。

## 6. 滚动风险与回滚

- 纯增量字段 + 展示调整，无数据迁移；回滚 = 还原代码，历史生成的 JSON 多两个键不影响旧代码（`.get` 读取）。
- 分组模式下部门名空（部门被删）回退「未命名部门」，不阻塞渲染。
