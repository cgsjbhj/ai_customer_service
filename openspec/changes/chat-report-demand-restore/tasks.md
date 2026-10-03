# Tasks

## 1. LLM 生成链路恢复（后端）

- [x] 1.1 从 git HEAD 恢复 `DEMAND_PROMPT` 并合入客户视角批提示词；`CustomerViewBatchResult`/`DayViewBatchResult` 加 `demand` 字段，`schemas.py` 中 `DemandItem/DemandAnalysisResult` 去除「已停用」标注；单测验证批结果解析 demand 维度（`tests/unit/test_chat_analysis_report_service.py`）
- [x] 1.2 服务层恢复 demand 维度处理：证据过滤、`_backfill_source_names` 回填 roomid/客户名、批内失败不阻塞 requirement；`demand_analysis_json` 落库（原始结构，不分组）；单测覆盖回填与降级空态
- [x] 1.3 module-status 恢复 demand 信号；集成测试验证 requirement 与 demand 信号并存（`tests/integration/test_chat_analysis_report_api.py`）

## 2. 查询分组与端点（后端）

- [x] 2.1 实现 `group_demands_by_owner_department` 纯函数 + `roomid → 部门名` 批量映射（Room→Staff→Department 三段查询，未绑定置底、部门按表序）；单测覆盖分组/未绑定/历史数据样例
- [x] 2.2 新增 `POST /chat-analysis/demand` 端点（分组结构 + 摘要；报告不存在/月报业务错误）；schema 加 `DemandListResponse`；集成测试正向 + 异常路径
- [x] 2.3 导出支持 `module=demand`（列：组别/诉求分类中文/标题/说明/来源客户，应用筛选，复用分组函数）；单测验证列与筛选口径（`tests/unit/test_chat_analysis_export.py`）

## 3. 平台页前端

- [x] 3.1 api 模块加 `DemandItem/DemandGroup/DemandData` 类型与 `getDemand()`；ModuleStatusData 加 demand；vitest 类型契约测试更新
- [x] 3.2 新增 `DemandSection.vue`（组块 + 分类标签 + 摘要卡 + 空态），导航注册于需求分析清单之后（业务序号顺延）；组件测试覆盖分组渲染与空态
- [x] 3.3 `useSectionFilters` 扩展组别/诉求分类筛选（计数、组块整体隐藏、状态保留/清空、导出联动）；`tests/unit/useSectionFilters.spec.ts` 补用例

## 4. 分享页

- [x] 4.1 分享数据组装接入 demand 分组（复用 2.1 函数）与 module 同口径；单测（`tests/unit/test_chat_report_share_service.py`）
- [x] 4.2 分享 HTML 渲染器加诉求内容分析区块（组块 + 原生 JS 组别/分类筛选 + CSV 导出 + 转义）；单测覆盖筛选脚本与转义（`tests/unit/test_chat_report_share_html.py`）

## 5. 集成验证

- [ ] 5.1 后端全量 `cd backend && .venv/Scripts/python.exe -m pytest --cov=app --cov-fail-under=70` 全绿
- [x] 5.2 前端全量 `cd frontend && npx vitest run` 全绿
- [ ] 5.3 手工核对：历史报告（含 demand 数据）在新栏目按组别展示；module-status/demand 信号；导出 xlsx 列与筛选一致
