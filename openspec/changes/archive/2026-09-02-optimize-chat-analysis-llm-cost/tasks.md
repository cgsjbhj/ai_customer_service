# 实施任务：聊天分析报告 LLM 费用优化

> 实施顺序按性价比排列；每个 P 级落地后跑单测 + 观察次日生产用量日志，达标（<10 元/日）即可停止追加后续杠杆。

## 1. P0 — date 级单次 LLM 分析（-66% 费用）

- [x] 1.1 `chat_analysis_report.py`：`process_date` 重构为两阶段——date 级先跑一次 `_classify_message_intents` + `_analyze_dimensions`，结果与 `exclude_msgids` 传入各 slot；`process_slot` 接受可选 `llm_context` 参数，缺省时保留原行为（单槽手动重跑兼容）
- [x] 1.2 date 级分析沿用 `source_fingerprint` 幂等（相同指纹且 succeeded → 复用已落库 LLM 结果，跳过调用）；`clear_existing=True` 强制重跑
- [x] 1.3 LLM 分析失败沿用 `last_error` 降级语义：slot 报告仍生成（LLM 段为空 + last_error），不互相阻断
- [x] 1.4 修正 `process_date` / `report_task` 过时 docstring（「day + evening 两槽」→ 实际三槽 + date 级 LLM 说明）
- [x] 1.5 `report_task.py:51` 等 `%s` 占位符改为 loguru `{}`（线上当前打印原文）
- [x] 1.6 单测：三槽复用同一份 LLM 结果（mock 断言 LLM 仅按 date 调用一次）、指纹幂等跳过、单槽手动重跑路径不回归

## 2. P0 — 失败块清零

- [x] 2.1 `invoker.py`：`invoke_json` 支持 `item_lenient` 模式——列表字段逐条 `model_validate`，坏条目剔除并 `logger.warning`（含条目摘要与计数），不整块失败
- [x] 2.2 意图分类调用启用 `item_lenient`；`MessageIntentItem.intent` 改 `Literal["consultation", "acknowledgment", "noise"]` 枚举约束
- [x] 2.3 `map_invoke`：块失败（降级链路耗尽）后对块执行**二分重试**（transcript 按字符对半、意图按条数对半，递归至最小粒度），仍失败才丢弃并告警
- [x] 2.4 `invoke_json` json_mode 解析失败分支在降级前 `_record_usage`（token 已消费必须入账）；`UsageTracker` 增加 `wasted_calls/wasted_output_tokens` 并在聚合日志呈现
- [x] 2.5 单测：坏条目剔除不炸块、二分重试路径（父块失败→两个子块成功）、失败调用用量入账断言

## 3. P1 — 输出 token 削减（模型不变，压输出体量）

- [x] 3.1 `_TranscriptCodec`：date 级 `msgid ↔ 短码` 映射；transcript/意图打包输出短码，LLM 结果回映射真实 msgid（失败条目按无证据剔除）
- [x] 3.2 schema/prompt 瘦身（`PROMPT_VERSION` → v4）：删 `MessageIntentItem.reason`；`intent` 改 `Literal["consultation","acknowledgment","noise"]` 枚举；`detail/sample_question/description` 限长 ≤50 字；每块条数上限（topics≤8 / demands≤15 / issues≤10 / product≤10）
- [x] 3.3 短编号后意图块回调 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK` 50 → 80（单测覆盖边界）
- [x] 3.4 单测：短编号编解码往返一致、回映射失败剔除、枚举拒绝非法 intent、限长/条数上限 prompt 文案存在性

## 4. P2 — 输入 token 削减与兜底（按实测费用决定启用）

- [x] 4.1 `CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED: bool = True`：≤8 字命中收尾词表直接归 acknowledgment、图片/空内容归 noise，不送 LLM（词表常量化可配置）
- [x] 4.2 `CHAT_ANALYSIS_MAX_LLM_ROOMS: Optional[int] = None`：`report_task` 透传既有 `max_llm_rooms` 参数
- [x] 4.3（条件启用）两批合一 `DayViewBatchResult{demand, service_quality, product_issues}`，`CHAT_ANALYSIS_MERGE_BATCHES: bool = False` 默认关闭，实测 >10 元才打开
- [x] 4.4 单测：预过滤命中/未命中分流、max_llm_rooms 截断、两批合一开关两态行为

## 5. 验证与归档

- [x] 5.1 全量 `pytest` 通过（本机以单文件为主：`test_chat_analysis_llm_invoker.py`、`test_chat_analysis_report_service.py`、`test_chat_analysis_report_task.py`；实测：unit 全量 795 通过 + 集成 chat_analysis API 10 通过，ruff format 已跑）
- [x] 5.2 生产观察次日日志：`calls ≈ 675`（非 2022）、json_mode 降级与分块失败 WARNING 归零、`wasted_output_tokens=0`（实测 2026-09-01：calls=299、wasted_calls=0、394s，全部达标；费用按结算单价 1.5/4.5 为 13.47 元，较基线 118.2 元 -88.6%，距 <10 元差 ~3.5 元）
- [x] 5.3 实测费用数据回填本变更 design.md 测算表，达标后 `/opsx:archive`（已回填双口径；<10 元补齐路径见 design.md「补齐」节：P2b 合批 + MAX_LLM_ROOMS，改配置即生效）
