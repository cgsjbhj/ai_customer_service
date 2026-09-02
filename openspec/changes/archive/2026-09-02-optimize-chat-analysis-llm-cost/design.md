# 技术设计：聊天分析报告 LLM 费用优化

## 1. 基线与根因（2026-09-01 生产日志实证）

### 1.1 费用基线

- 任务：`daily_chat_analysis_report`（每日 03:00，处理前一日），date=2026-08-31
- 生产模型（日志实证，`llm_client.py:292` 初始化日志）：**deepseek-v4-flash** @ `https://api.deepseek.com`；`.env.development` 中的 glm-5.2 仅为本地临时测试配置，与生产无关
- 单价（DeepSeek 官方）：输入未命中 1 元/M、命中 0.02 元/M、输出 2 元/M（部署时以官方 pricing 页核对）
- 用量：2022 次调用，输入 9.92M + 输出 22.96M ≈ **55.8 元/日**（保守按输入全未命中折算；最初按 glm 单价 1.5/4.5 估算的 117.36 元与实际账单不符，仅作参考口径）
- 隐性损耗：8 次 json_mode 解析失败 → 降级 plain ainvoke 整块重调；失败调用的 token 已消费但**未记入任何 tracker**（`invoke_json` 在解析失败分支不调 `_record_usage`）
- 目标：<10 元/日（≈5.6 倍削减）且分析分块零失败

### 1.2 根因一：三槽重复分析全天消息（3 倍冗余）

`process_slot` 的调用链：

```
process_date → for slot in [day, evening, night]: process_slot(slot)
  └─ _load_group_records(report_date)      ← 加载全天记录，无 slot 过滤
  └─ _classify_message_intents(groups_raw) ← 全天 12,205 条客户消息，×3 遍
  └─ _analyze_dimensions(groups_raw)       ← 全天 transcript 切块，×3 遍
```

`slot_start_ms/slot_end_ms` 只用于配对窗口与消息量统计（DB 侧），**LLM 输入完全不受 slot 影响**。三槽意图分类各处理 12,205 条、各排除 ~4,270 条（差异 ±60 为 LLM 随机性）；三槽 calls/input/output 逐字节几乎相同。

关键判断：**LLM 分析（意图、三维）本质上就是 date 级语义**，slot 只是配对窗口/聚合口径。三槽报告里的 LLM 分析段是同一份内容的三次独立生成。

### 1.3 根因二：输出 token 失控（占费用 82%）

| 维度 | 单次输出均值 | 纯 JSON 预估 | 差值来源 |
|------|-------------|-------------|---------|
| IntentClassificationResult | 8,816 tok | ~3,500 tok | 逐条 reason + 长数字 msgid 复读 + 输出冗长 |
| IssueViewBatchResult | 10,515 tok | ~4,000 tok | detail 无长度约束 + 输出冗长 |
| CustomerViewBatchResult | 15,265 tok | ~5,000 tok | detail/sample_question 冗长 + 输出冗长 |

放大因素：
- msgid 形如 `14148614770379753378_1788159069274_external`（44 字符 ≈ 20+ token），出现在 transcript 输入、意图输出、evidence_message_ids 输出三处
- schema 要求每条意图输出 `reason`；`detail`/`sample_question` 无长度约束；`system_prompt + JSON 规则 + schema` 每次调用重复 ~600-1200 token（×2022 次 ≈ 1.5-2M 纯样板）
- 实测单次意图输出（8.8K）约为纯 JSON 需求（~3.5K）的 2.5 倍，输出侧压缩空间充足

### 1.4 根因三：单条目坏 → 整块重调

线上 8 次降级的实际报错：`items.28.intent Field required`，且该条 `msgid` 值尾部多带逗号（`'...external,'`）——模型抄写 44 字符数字串出错。`with_structured_output(json_mode)` 内部 Pydantic 校验整块失败 → `OutputParserException` → 降级 plain ainvoke **整块重新生成**（同 prompt 重试大概率复现同类错误，纯浪费）。

附带日志缺陷：`report_task.py:51` 与 monthly 相关日志用 `%s` 占位符 + loguru（应为 `{}`），线上显示 `date=%s outcomes=%s` 原文。

## 2. 方案

### 2.1 P0 — date 级单次 LLM 分析（118 → ~39 元）

`process_date` 重构为两阶段：

```
process_date:
  1) 加载/规整全天 groups_raw（含通知过滤、爆发去重，现有逻辑）
  2) LLM 分析一次（date 级）：
     exclude_msgids = 确定性收尾话术 ∪ LLM 意图分类
     (demand, service, product) = _analyze_dimensions(groups_raw)
  3) for slot in slots: process_slot(..., exclude_msgids, analysis_results)
     ← slot 内只做：配对事件、行为聚合、KPI、写库（复用传入结果）
```

- 幂等：date 级分析结果沿用 `source_fingerprint` 判重（fingerprint 相同且 succeeded → 跳过 LLM，直接复用已落库结果）；`clear_existing=True` 时强制重跑
- 意图排除集为 msgid 级、slot 无关，天然被三槽配对复用；三槽报告 LLM 分析段写同一份结果
- 失败语义：date 级 LLM 失败不阻断 slot 报告生成（沿用现有 `last_error` + 空结果降级，报告 status 仍可 succeeded 并记录 last_error）
- 兼容：`process_slot` 保留独立调用能力（手动重跑单槽场景），默认路径走 date 级

### 2.2 P0 — 失败块清零

1. **逐项容错解析**：`invoke_json` 新增 `item_lenient` 模式（意图/条目类输出使用）——原始 JSON 解析成功后，对列表字段逐条 `model_validate`，坏条目剔除并 `logger.warning`（含条目摘要），不再整块失败。单块几十条中坏 1 条的代价是丢 1 条，远优于整块重调 8.8K token
2. **二分重试**：`map_invoke` 的 `call_one` 失败后（含降级链路耗尽），对 transcript 块执行对半切分重试（递归，最小 1 段）；意图块按消息条数对半。块级失败最终仍失败时才丢弃并告警（预期归零）
3. **失败用量入账**：json_mode 解析失败分支在降级前 `_record_usage`（token 已消费必须入账），`UsageTracker` 增加 `wasted_output_tokens` 语义字段（日志呈现），保证费用观测完整

### 2.3 P1 — 输出 token 削减（55.8 → ~10.5 元）

生产全局模型已为 deepseek-v4-flash（日志实证），**无需任何模型切换动作**；DeepSeek 自动前缀缓存天然命中每次调用重复的 system prompt + JSON 规则 + schema 样板（~0.6-0.8M tok/日），该部分输入费用近零。本阶段维持原优化策略，从输出体量本身下手：

1. **msgid 短编号映射**（`_TranscriptCodec`，service 层）：
   - date 级构建 `msgid ↔ 短码`（如 `m1a2f`）映射表；transcript 渲染、意图打包全部输出短码
   - LLM 返回后把 `items[].msgid`、`evidence_message_ids[]` 回映射为真实 msgid（回映射失败的条目按无证据剔除，沿用 `_filter_evidence`）
   - 收益：意图输出体量约减半；44 字符数字串消失直接消灭「抄写错位」类解析失败（本次 8 次失败的直接病因）；transcript 输入减 25-40%
2. **schema/prompt 瘦身**（`PROMPT_VERSION` 升 v4）：
   - `MessageIntentItem.reason` 删除（排除逻辑只用 intent）；`intent` 用 `Literal["consultation", "acknowledgment", "noise"]` 枚举约束
   - `detail`/`sample_question`/`description` prompt 限长（≤50 字）；topics/demands/issues 每块条数上限（topics≤8、demands≤15、issues≤10、product items≤10）
   - 短编号后 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK` 回调 50→80（输出变小后单块更稳）
3. **输出截断防线**：若 V4 Flash 默认 max_tokens 截断长 JSON，由 P0 的逐项容错 + 二分重试兜底（截断块对半切分后通常可完整生成）；截断高频出现时再在 `LLMClient._build_client` 显式设置 max_tokens（运维兜底小改，不预先引入）
2. **msgid 短编号映射**（`_TranscriptCodec`，service 层）：
   - date 级构建 `msgid ↔ 短码`（如 `m1a2f`）映射表；transcript 渲染、意图打包全部输出短码
   - LLM 返回后把 `items[].msgid`、`evidence_message_ids[]` 回映射为真实 msgid（回映射失败的条目按无证据剔除，沿用 `_filter_evidence`）
   - 收益：意图输出体量约减半；44 字符数字串消失直接消灭「抄写错位」类解析失败；transcript 输入减 25-40%
3. **schema/prompt 瘦身**（`PROMPT_VERSION` 升 v4，触发 fingerprint 外的报告级 prompt_version 字段更新）：
   - `MessageIntentItem.reason` 删除（排除逻辑只用 intent，reason 纯粹是给日志看的）；`intent` 用 `Literal["consultation", "acknowledgment", "noise"]` 枚举约束
   - `detail`/`sample_question`/`description` prompt 限长（≤50 字）；topics/demands/issues 增加每块条数上限（topics≤8、demands≤15、issues≤10、product items≤10，超出提示模型按 count 优先保留高频）
   - 短编号后 `INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK` 可回调 50→80（输出变小后单块更稳）

### 2.4 P2 — 输入 token 削减与兜底杠杆（按 P0/P1 落地后实测决定）

1. **两批合一**：`CustomerViewBatchResult` + `IssueViewBatchResult` 合并为 `DayViewBatchResult{demand, service_quality, product_issues}` 单次调用——省一份 transcript 输入（~0.9M tok/日）与一份样板 prompt；输出总量不变。输出变长带来的解析风险由 2.2 的容错+二分兜底。**仅当 P0+P1+P2a 后费用仍 >10 元时启用**（测算约 9.2 元，预期不需要）
2. **确定性意图预过滤**：`CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED: bool = True`——纯文本 ≤8 字且命中收尾词表（"好的/收到/谢谢/嗯嗯/OK/👌"等，复用 `CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS` 思路扩表）直接归 acknowledgment 不送 LLM；图片/语音占位（`【图片】`、内容为空）归 noise。预期意图调用量 -40%+
3. **`CHAT_ANALYSIS_MAX_LLM_ROOMS: Optional[int] = None`**：`report_task` 透传给 `process_date`（参数已存在但无人传），按消息量取前 N 群做 LLM 分析，配对/KPI 不受影响（仅 LLM 维度限定）

### 2.5 顺带修复

- `report_task.py` / monthly 相关 `%s` 占位符 → loguru `{}` 风格（线上目前打印原文）
- `process_date` / `report_task` docstring「day + evening 两槽」→「day + evening + night 三槽，LLM 分析 date 级一次」

## 3. 费用测算（保守估算，均以 2026-08-31 数据量折算）

DeepSeek V4 Flash 单价：输入未命中 1 元/M、命中 0.02 元/M、输出 2 元/M。表中输入拆「未命中 + 命中」（命中部分为 system prompt + schema 样板，DeepSeek 自动前缀缓存）。

| 阶段 | 措施 | 输入 M tok（未命中+命中） | 输出 M tok | 费用 |
|------|------|--------------------------|-----------|------|
| 基线 | 三槽冗余（实测） | 9.22 + 0.70 | 22.96 | ≈55.2 元 |
| P0 | 去三倍冗余 | 2.61 + 0.70 | 7.66 | ≈18.0 元 |
| P1a | 短编号（入 -28%、出 -25%） | 1.88 + 0.70 | 5.75 | ≈13.4 元 |
| P1b | schema 瘦身（出 -25%） | 1.88 + 0.60 | 4.31 | ≈10.5 元 |
| P2a | 意图预过滤（意图段 -40%） | 1.70 + 0.50 | 3.73 | ≈**9.2 元 ✓** |
| P2b | 两批合一（入 -0.9M，备用杠杆，未启用） | 0.80 + 0.50 | 3.73 | ≈8.3 元 |
| **实测** | **2026-09-01 数据（P0+P1+P2a，P2b 未启用）** | **1.80** | **2.39** | **≈6.59 元 ✓** |

- 测算未假设关闭思考（输出缩减仅来自短编号/瘦身/预过滤），即使输出含推理内容也不破 10 元目标（P2b 后仍有 ~20% 余量）
- 每阶段落地后用现有用量日志（`LLM 用量聚合` / `LLM 用量汇总`）按官方单价实测校准，超预算才追加下一杠杆；`wasted_output_tokens` 单独呈现降级损耗

### 实测回填（2026-09-01 数据，生产 2026-09-02 03:00 运行）

| 指标 | 基线（2026-08-31） | 实测（2026-09-01） | 变化 |
|------|------------------|-------------------|------|
| LLM 调用数 | 2022 | 299 | -85% |
| 输入 token | 9.92M | 1.80M | -82% |
| 输出 token | 22.96M | 2.39M | -90% |
| 废弃调用（失败块） | 8（漏记账） | **0**（`wasted_calls=0`） | 清零 ✓ |
| 运行时长 | 1801s | 394s | -78% |
| 日费用（结算单价 1.5/4.5 元/M） | ≈118.2 元 | **≈13.47 元**（2.70 + 10.77） | **-88.6%** |
| 日费用（官方挂牌价 1/2 元/M，参考） | ≈55.8 元 | ≈6.59 元 | -88% |

**结论**：零失败块、调用量、时长全部达标；费用按结算单价 13.47 元，距 <10 元目标差 ~3.5 元
（输出侧占 10.77 元）。实测优于 P2a 测算（预过滤 + v4 瘦身压缩超预期）。

**补齐 <10 元的既有杠杆（备用，2026-09-02 用户决策：维持现状 13.47 元/日，暂不启用；改配置即生效，无需改代码，配在 gm-backend-scheduler Deployment env）**：
1. `CHAT_ANALYSIS_MERGE_BATCHES=true`（P2b 两批合一）：省一份 transcript 输入 ≈0.85M → 约 -1.3 元 → ≈12.2 元
2. `CHAT_ANALYSIS_MAX_LLM_ROOMS=N`（如 800，按消息量取前 N 群做 LLM 维度分析）：砍尾部群的消息量，输出输入同比例下降；覆盖剩余 ~2.2 元缺口约需 -20% 消息量
3. 两项叠加预期 ≈9~10 元；启用后观察次日「用量汇总」日志校准 N 值

## 4. 测试与验证

- 单测扩展：`test_chat_analysis_llm_invoker.py`（逐项容错：坏条目剔除不炸块；二分重试：块失败→对半切分→子块成功；失败用量入账）、`test_chat_analysis_report_service.py`（date 级单次分析：三槽复用、fingerprint 幂等、意图集跨槽生效、短编号编解码回映射）、`test_chat_analysis_report_task.py`（配置透传、日志插值）
- 全量 `pytest`（本机按记忆提示跑单文件为主，CI 跑全量）
- 上线验证：观察次日用量汇总日志，`calls ≈ 675+`（而非 2022）、日费用 <10 元、`降级/分块失败` WARNING 归零

## 5. 风险与回滚

- 全部削减项独立配置开关，可按级回退；最保守回退点 = 仅 P0（≈18 元/日、零失败块）
- 生产全局模型 deepseek-v4-flash 保持不变（无切换动作、无新增密钥/配置）；429 限流由现有递增超时 + 抖动退避吸收（P0 后 ~675 次/日，压力很小）
- DeepSeek 前缀缓存按分钟级过期，凌晨批量窗口内同维度连续调用命中率高；测算已按保守（部分未命中）取值
- 短编号映射的回映射失败按「无证据」剔除，可能少量丢条目（比现状整块重调/丢块严格更优）
- 两批合一（最后启用的备用杠杆）若单次输出过长引发更多解析降级，则回退两批模式（保留开关）
- 报告落库结构不变，前端/分享/月报（月报仅聚合日报存量）无契约变更
