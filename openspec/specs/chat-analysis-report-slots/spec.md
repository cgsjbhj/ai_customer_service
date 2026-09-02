# chat-analysis-report-slots Specification

## Purpose

聊天分析报告的回复时长分桶统计：一览图的回复时长分桶分布、绑定员工的细分回复时间矩阵，以及定时任务 LLM 调用开关的默认行为。

## Requirements

### Requirement: 一览图回复时长分桶分布恢复

`aggregate_overview` SHALL 按事件表 `bucket` 列 group-by 计数，在 overview JSON 中返回 `buckets` 字典，键覆盖 `under_1/1_5/5_15/15_30/over_30/unanswered` 全集（无事件的分桶补 0）。前端一览图 SHALL 在 KPI 卡片下渲染分桶分布表（分桶/次数/占比），Markdown 报告 SHALL 保留「回复时长分桶分布」表且有真实计数。

#### Scenario: 分桶计数与占比

- **WHEN** 某时段事件含 1 条 `1_5`、1 条 `5_15`、1 条 `unanswered`、1 条 `under_1`
- **THEN** overview `buckets` 返回 `{under_1:1, 1_5:1, 5_15:1, 15_30:0, over_30:0, unanswered:1}`，前端表格显示 4 行非零与 2 行零计数

### Requirement: 绑定员工细分回复时长分桶

员工时效聚合 SHALL 为独占轨员工条目与共享轨个人首响贡献条目计算 `reply_time_buckets`（键：`under_5/5_10/10_15/15_30/over_30`，全键补 0），边界归上界（300s→`5_10`、600s→`10_15`、900s→`15_30`、1800s→`over_30`）。Markdown 报告 SHALL 另起一栏「绑定员工回复时间细分」，独占轨（含未分配部门员工）与共享轨各渲染一张明细表，**矩阵形态：每行为一名员工（姓名），每列为一个回复时间段（0-5/5-10/10-15/15-30/30+ 分钟），单元格值为该时间段内的回复次数**，含合计列，无绑定数据时输出占位行。前端员工时效区 SHALL 渲染同形态的独立矩阵表（独占组表含部门列，共享组表为首响口径），**分桶列不内嵌在员工时效汇总宽表中**，缺失键显示 0。

#### Scenario: 独占轨员工分桶

- **WHEN** 某员工独占轨已回复等待时长为 60s、120s、1000s
- **THEN** 其 `reply_time_buckets` 为 `{under_5:2, 5_10:0, 10_15:0, 15_30:1, over_30:0}`，Markdown 表该行显示 `| 员工 | 2 | 0 | 0 | 1 | 0 | 3 |`（行=员工，列=时间段，值=次数）

#### Scenario: 前端矩阵表形态

- **WHEN** 员工时效区渲染独占组矩阵表，某员工分桶为 under_5=2 / 10_15=1
- **THEN** 该员工占一行（部门列 + 员工姓名列），列头依次为 0-5分 / 5-10分 / 10-15分 / 15-30分 / 30分+ / 合计，单元格值为次数（2/0/1/0/0/3）；汇总宽表（平均等待/P90 等）不含分桶列

#### Scenario: 无绑定员工数据

- **WHEN** 某时段 staff_snapshot 无独占/共享条目
- **THEN** Markdown 该栏输出「_暂无绑定员工回复数据（需先完成群绑定）_」

### Requirement: 定时任务默认关闭 LLM 调用

`CHAT_ANALYSIS_LLM_ENABLED` 默认值 SHALL 为 `False`：定时任务以 `skip_llm=True` 运行，跳过意图分类与三维 LLM 分析；配对、KPI、分桶、员工时效、行为数据 SHALL 照常生成。部署层可通过环境变量注入 `true` 恢复 LLM 分析，无需改代码。

#### Scenario: 默认关闭

- **WHEN** 未注入 `CHAT_ANALYSIS_LLM_ENABLED` 运行定时任务
- **THEN** `process_date` 收到 `skip_llm=True`，报告生成期间不发起任何大模型请求，overview/staff_snapshot/behavior JSON 正常写入

#### Scenario: 显式开启

- **WHEN** 注入 `CHAT_ANALYSIS_LLM_ENABLED=true`
- **THEN** `process_date` 收到 `skip_llm=False`，意图分类与三维 LLM 分析照常执行

### Requirement: 凌晨报告时段

系统 SHALL 支持 `night` 报告时段，窗口为上海时区 00:00-09:00，消息按 msgtime 归属**当天**报告（左闭右开 `[00:00, 09:00)`）。

#### Scenario: 时段常量定义

- **WHEN** 查看 `TIME_SLOTS` / `SLOT_LABELS`
- **THEN** 存在 `"night": (0, 0, 9, 0)` 与 `"night": "凌晨(00:00-09:00)"`

#### Scenario: 凌晨消息归属当天报告

- **WHEN** 消息 msgtime 为 2026-08-14 05:30（上海时区）
- **THEN** 其归属 report_date=2026-08-14、time_slot=night 的窗口

#### Scenario: 窗口边界

- **WHEN** 消息 msgtime 恰好为 09:00:00
- **THEN** 归属 day 时段而非 night（左闭右开）
- **WHEN** 消息 msgtime 恰好为 00:00:00
- **THEN** 归属 night 时段

#### Scenario: 跨接回合归属

- **WHEN** 某回合 question 在 08:55、reply 在 09:05
- **THEN** 该回合同时满足 night（question 在窗内）与 day（reply 在窗内）的配对规则，与现有跨接语义一致

#### Scenario: 定时任务自动生成

- **WHEN** 每日 03:00 `daily_chat_analysis_report` 任务执行 `process_date`
- **THEN** 自动生成前一日的 day / evening / night 三个时段报告

#### Scenario: 手动补跑指定凌晨时段

- **WHEN** 执行 `run_chat_analysis_report.py --date 2026-08-13 --slot night`
- **THEN** 仅生成/重建 2026-08-13 的 night 报告

#### Scenario: 前端时段下拉

- **WHEN** 某日期存在 night 时段报告
- **THEN** 报告页时段下拉显示「凌晨 (00:00-09:00)」选项且可正常查询各模块
- **WHEN** 某日期不存在 night 时段报告
- **THEN** 下拉不显示该选项

### Requirement: LLM 分析按日期单次执行并三槽复用

`process_date` SHALL 将消息意图分类与三维 LLM 分析提升到 date 级执行一次，三个时段（day/evening/night）报告 SHALL 复用同一份 LLM 分析结果与意图排除集；时段级处理仅保留配对事件、行为聚合、KPI 统计与落库。date 级分析 SHALL 沿用 `source_fingerprint` 幂等（指纹一致且 succeeded 时复用已落库结果、跳过 LLM 调用），`clear_existing=True` 时强制重跑。

#### Scenario: 三槽仅触发一次 LLM 分析

- **WHEN** `daily_chat_analysis_report` 处理某日数据（day+evening+night 三槽）
- **THEN** 意图分类与三维分析各只执行一次，三槽报告中的 LLM 分析段内容一致，意图排除集对三槽配对同时生效

#### Scenario: 指纹未变时重跑不重复计费

- **WHEN** 同一日期因故再次执行 `process_date` 且源数据指纹与已成功报告一致
- **THEN** 跳过 LLM 调用直接复用结果，无新增 token 消耗

#### Scenario: 单槽手动重跑兼容

- **WHEN** 运维单独重跑某一时段（`process_slot` 直调）
- **THEN** 该槽仍可独立完成完整流程（含必要的 LLM 分析），行为不回归

#### Scenario: LLM 失败不阻断报告

- **WHEN** date 级 LLM 分析失败
- **THEN** 三槽报告仍生成（LLM 段为空结果），`last_error` 记录异常类型，任务状态为降级成功而非失败
