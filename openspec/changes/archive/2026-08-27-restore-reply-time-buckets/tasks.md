## 1. 后端 Repository 层

- [x] 1.1 `aggregate_overview` 补回 bucket group-by：返回 `buckets` 全键字典（缺省补 0），`BUCKET_ORDER` 注释更新

## 2. 后端归责策略层

- [x] 2.1 `attribution_strategy.py` 新增 `REPLY_TIME_BUCKETS` / `_reply_time_bucket`（边界归上界）/ `_bucketize`（全键补 0）
- [x] 2.2 独占轨员工条目（含 `_group_by_department` compact 投影）新增 `reply_time_buckets`
- [x] 2.3 共享轨 `_individual_contrib` 条目新增 `reply_time_buckets`

## 3. 后端 Service / Schema 层

- [x] 3.1 `_render_staff_reply_buckets_md`：独占轨（按部门平铺 + 未分配）与共享轨各一张明细表，无数据占位
- [x] 3.2 `_build_markdown` 插入「二、绑定员工回复时间细分」，原二~六章重编号为三~七
- [x] 3.3 `schemas/chat_analysis_report.py`：`StaffTimelinessItem` / `SharedIndividualContrib` 新增 `reply_time_buckets: Dict[str, int]`

## 4. 定时任务 LLM 开关

- [x] 4.1 `config.py` `CHAT_ANALYSIS_LLM_ENABLED` 默认 `False`，注释更新（六维→三维、说明默认关闭原因）
- [x] 4.2 `.env.example` 同步为 `false`

## 5. 前端

- [x] 5.1 `chat-analysis-report.ts`：`OverviewKpi.buckets` 可选字段、`ReplyTimeBuckets` 类型、两个条目接口增加 `reply_time_buckets?`
- [x] 5.2 `ChatAnalysisView.vue`：一览图分桶分布表（computed + DataTable，标题「回复时长分桶分布（全部回合）」）；员工回复时间细分改为**独立矩阵表**（行=员工姓名、列=回复时间段 0-5/5-10/10-15/15-30/30+、值=次数，独占组表含部门列 + 合计列，共享组表为首响口径），不内嵌在汇总宽表；导入 `computed` / `ReplyTimeBuckets`

## 6. 测试

- [x] 6.1 `test_chat_analysis_report_repository.py`：overview buckets 全键断言
- [x] 6.2 `test_attribution_strategy.py`：独占/共享分桶断言 + `test_reply_time_bucket_boundaries` 边界测试
- [x] 6.3 `test_chat_analysis_report_service.py`：Markdown 章节重编号断言更新 + `_render_staff_reply_buckets_md` 有数据/空数据两用例
- [x] 6.4 前端 `ChatAnalysisView.spec.ts`：一览分桶表渲染 + 员工分桶矩阵表用例（单元格级断言：张三行 `['客服部','张三','2','0','1','0','0','3']`、李四行 `['李四','1','0','0','0','1','2']`；DataTable/Tooltip stub 增强）
- [x] 6.5 验证：后端定向测试通过；后端全量 `pytest --no-cov -q` 839 passed / 12 failed（12 个失败经 git stash 干净树复现，均为存量：5×yjy_adapter + 5×security 定日期过期 + 2×admin 角色重复创建）；前端 `vue-tsc --noEmit` 通过、`npx vitest run` 93/93 通过
