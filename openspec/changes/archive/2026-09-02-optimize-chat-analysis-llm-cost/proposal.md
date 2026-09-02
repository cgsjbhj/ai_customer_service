# 聊天分析报告 LLM 费用优化（118 元/日 → <10 元/日）与失败块清零

## Why

生产环境 2026-09-01 调度器日志（`gm-backend-scheduler` pod，date=2026-08-31 数据）实测：

| slot | calls | input_tokens | output_tokens |
|------|-------|--------------|---------------|
| day | 674 | 3,309,991 | 7,688,974 |
| evening | 674 | 3,302,613 | 7,625,472 |
| night | 674 | 3,304,044 | 7,641,730 |
| **合计** | **2022** | **9,916,648** | **22,956,176** |

生产模型经日志实证为 **deepseek-v4-flash**（`api.deepseek.com`；`.env.development` 中的 glm-5.2 仅为本地临时测试配置），按官方单价（输入未命中 1 元/M、命中 0.02 元/M、输出 2 元/M）折合 **≈55.8 元/日**（最初按 glm 单价折算的 117.36 元与实际账单不符）；另有 8 次 json_mode 解析失败降级的隐性损耗未入账。目标：**日费用 < 10 元（≈5.6 倍削减），且分析分块零失败**。

三个根因：

1. **三倍冗余**：`process_date` 默认跑 day+evening+night 三槽，而意图分类与三维分析的 LLM 输入**未按 slot 窗口过滤**——三槽对同一批全天消息（1046 群 / 12,205 条客户消息）各完整分析一遍，三槽用量逐字节几乎相同（差异 <0.3%，纯 LLM 随机性），结果重复落库三份。
2. **输出 token 失控**（占费用 82%）：单次意图分类输出 8.8K token（纯 JSON 预估 ~3.5K），单次客户视角批输出 15.3K token——长数字 msgid（44 字符）在输入/输出双侧反复出现、schema 要求逐条 `reason`、`detail`/`sample_question` 无长度约束，输出体量约为纯 JSON 需求的 2.5 倍。
3. **失败块 = 单条目校验失败放大为整块重调**：线上 8 次解析降级的直接病因是一条 item 的 msgid 被模型抄写时尾部多带逗号、`intent` 字段缺失（`items.28.intent Field required`），Pydantic 整块校验失败 → 降级 plain ainvoke **整块重新生成**（额外计费且失败调用的 token 漏记账）。

## What Changes

- **P0 按日期执行一次 LLM 分析**：意图分类 + 三维分析提升到 date 级执行一次，三个 slot 报告复用同一份结果（意图排除集本就是 msgid 级、slot 无关）；slot 循环只保留配对/KPI/行为聚合。费用 118 → ~39 元。
- **P0 失败块清零**：意图/条目类输出改为**逐项容错解析**（坏条目剔除并告警，不炸整块）；块级失败增加**二分重试**（对半切分重生成，递归至最小粒度），`map_invoke` 不再静默丢块；json_mode 失败调用的 token 用量也记入 tracker（费用可观测）。
- **P1 输出 token 削减**（维持原优化策略，不涉模型变更）：msgid → 短编号映射（transcript 与输出双侧，本地回映射，顺带消灭长数字串抄写错位类解析失败）；schema/prompt 瘦身（intent 去 `reason`、枚举约束、detail/sample_question 限长 ≤50 字、每块条数上限、意图块 50→80 条回调）。费用 55.8 → ~10.5 元。
- **P2 输入 token 削减（按实测费用决定启用）**：两批合并为单批调用（demand+service+product 一次输出，省一份 transcript 输入）；确定性意图预过滤（正则命中明确收尾话术直接排除，不送 LLM）；`CHAT_ANALYSIS_MAX_LLM_ROOMS` 配置化兜底杠杆。
- **顺带修复**：`report_task.py` 完成日志 `%s` 占位符未插值（loguru 应为 `{}`）；`process_date` docstring「day + evening 两槽」过时描述。

## Capabilities

### New Capabilities

- `chat-analysis-llm-cost-control`: 分析管线 LLM 费用控制——独立模型配置与思考开关、msgid 短编号映射、确定性意图预过滤、输出条数/长度上限、日费用观测

### Modified Capabilities

- `chat-analysis-report-slots`: 日报 LLM 分析从「每 slot 一次」改为「每日期一次、三槽复用」
- `chat-analysis-llm-invoker`: 逐项容错解析、失败块二分重试（替代静默丢弃）、失败调用用量入账

## Impact

- 后端 `app/services/chat_analysis_report.py`（编排重构：date 级分析 + 短编号编解码）、`app/agents/chat_analysis_report/invoker.py`（容错解析/二分重试/用量入账）、`app/agents/chat_analysis_report/schemas.py` + `prompts.py`（瘦身）、`app/core/config.py`（P2 预过滤/群数上限配置）、`scheduler/chat_analysis/report_task.py`（日志修复 + 配置透传）
- 报告产物 schema 不变（demand/service/product/intent JSON 落库结构保持），前端与分享链路无感知；三个 slot 报告的 LLM 分析段从「三份随机差异」变为「同一份」，属质量提升而非破坏
- 全局模型维持 deepseek-v4-flash 不变（无部署变更、无新增密钥）；客服对话等其它 LLM 调用方不受本变更影响
- 风险与回滚：全部削减项均有配置开关，极端情况可回退到仅 P0（费用 ~18 元/日、零失败块）
