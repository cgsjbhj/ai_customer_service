# 技术设计：停用每日群聊摘要定时任务 + 抽取 LLM 调用模块

## Context

- 调度器（`scheduler/scheduler.py`）通过 `_TASK_MODULES` 显式 import 任务模块触发 `@task` 注册，任务定义持久化在 RedisStore（`asyncz:tasks` key）。当前注册 3 个任务：聊天分析报告（`daily_chat_analysis_report`）、群聊摘要（`daily_chat_summary`）、聊天记录采集（`daily_chat_sync`）。
- 每日群聊摘要定时任务不再需要自动执行，但业务代码（service/repository/models/手动脚本）保留，以便日后恢复或手动触发。
- `app/services/chat_analysis_report.py`（1833 行）混合了业务编排（意图分类过滤、配对落库、行为聚合、报告构建）与 LLM 调用基础设施（重试、json_mode 三层兜底、并发 map_reduce）。LLM 相关方法均不读写 `self` 的实例状态（仅相互调用），具备无成本抽取条件。

## Goals / Non-Goals

**Goals:**

- 停用每日群聊摘要定时任务，并保证 Redis store 中的残留任务定义在新版本部署后被清理，不再触发
- 把 LLM 调用基础设施抽到独立模块 `app/agents/chat_analysis_report/invoker.py`，service 保留业务编排；重构部分行为完全不变（纯搬迁）
- **Token 用量可观测**：逐调用 / 按维度 / 报告级三层真实 token 用量日志（来自 LLM 响应 `usage_metadata`，非估算）
- **Token 用量削减**：6 维分析合并为 2 批调用，transcript 输入 token 减约 2/3
- **降低输出错误率**：强化 JSON 格式约束（针对线上大量 json_mode 解析失败）
- **吞吐提升**：单次尝试超时扩大 10 倍（60/90/120 → 600/900/1200s），并发 50 → 200
- 既有单测迁移到新模块并通过全量 pytest

**Non-Goals:**

- 不删除群聊摘要的 service/repository/models/API/脚本/测试
- 不把 invoker 抽象为跨服务通用组件（仅服务聊天分析报告；通用化等第二个使用方出现再做）
- 不修改 `llm-client`（`LLMClient` 单例）规范与行为
- 不改变重试次数与兜底链路结构（重试 2 次、json_mode → plain → 纠错三层不变；仅数值调整）
- 不做意图预过滤（用意图分类结果剔除 ack/noise 消息缩小 6 维输入）——影响分析质量，待用量日志数据支持后再评估
- 不把用量持久化到 DB（本期仅结构化日志；入库待有观测数据后再定）

## Decisions

### D1：停用方式 = 从 `_TASK_MODULES` 移除 + `_REMOVED_TASK_IDS` 清单

- **选择**：`scheduler.py` 中移除 `"scheduler.chat_summary.summary_task"` 一行；新增 `_REMOVED_TASK_IDS: Tuple[str, ...] = ("daily_chat_summary",)`，`register_tasks()` 在注册循环前遍历该清单执行 `delete_task`（`contextlib.suppress(TaskLookupError)` 静默处理不存在）。
- **为什么**：任务定义持久化在 Redis，`register_tasks` 只对"注册清单内"的 id 做 delete+add，旧任务 id 不在清单内则永远残留并继续触发。清理清单方案部署一次即完成清理，幂等可重复。
- **备选否决**：
  - 手动删 Redis key（`asyncz:tasks`）— 依赖人工操作，多环境（测试/预发/生产）易漏，且该 key 是整体序列化结构，手工操作风险高。
  - 保留注册但把 cron 设为远期日期 — 语义含糊，任务仍出现在注册表与监控中。

### D2：invoker 形态 = 模块级函数，放 `app/agents/chat_analysis_report/invoker.py`

- **选择**：与 prompts.py/schemas.py 同级，放置于该 agent 子包；函数均为模块级（`invoke_with_retry`、`invoke_json`、`_plain_ainvoke_with_correction`、`_corrective_reinvoke`、`strip_code_fence`、`build_json_mode_system_prompt`、`split_transcript`、`map_invoke`），LLM 常量同模块定义并导出。
- **为什么**：原方法不依赖实例状态；模块函数最简、可单测、无类样板。放 agent 子包符合 backend CLAUDE.md「一 agent 一子包」的目录约定。
- **备选否决**：
  - `LlmInvoker` 类 — 无状态却要实例化/传参，纯样板。
  - service mixin 拆文件 — 仍是 God-class 的一部分，边界不清晰。

### D3：`map_invoke` 日志上下文的处理

原 `_map_invoke` 日志带 `self._report_date` / `self._time_slot`。抽取后 `map_invoke(prompt, model, chunks_text, dimension_label, *, report_date=None, time_slot=None)` 以关键字参数接收业务上下文，仅供日志展示；缺省 None 不影响行为。

### D4：业务分块策略留在 service

`MAX_TRANSCRIPT_CHARS`（单块字符预算）是切分预算但被 `split_transcript` 消费 — 随 `split_transcript` 移入 invoker 并导出；`INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK`（按消息条数切分）是意图分类业务策略，留在 service。

### D5：测试迁移策略

`tests/unit/test_chat_analysis_report_invoke_json.py` 现有用例直接针对 `_invoke_json`/`_invoke_with_retry` — 改 import 与调用点（`service._invoke_json(...)` → `invoker.invoke_json(...)`），用例逻辑不变；文件更名为 `test_chat_analysis_llm_invoker.py`。`test_chat_analysis_report_service.py` 若 mock 上述方法，改为 mock invoker 模块函数。scheduler 清理逻辑在 `test_chat_summary_task.py` 或新增用例中覆盖（构造 scheduler mock，断言 `delete_task("daily_chat_summary")` 被调用且 id 不存在时不抛错）。

### D6：Token 用量提取 = `include_raw=True` 读取 `usage_metadata`

- **选择**：`invoke_json` 的结构化调用改为 `llm.with_structured_output(payload_model, method="json_mode", include_raw=True)`；返回 dict 中的 `raw`（AIMessage）携带 langchain 标准化的 `usage_metadata`（`input_tokens` / `output_tokens` / `total_tokens`），从该处提取真实用量。plain ainvoke 路径直接读 `response.usage_metadata`。
- **为什么**：`with_structured_output` 默认只返回解析后的 Pydantic 实例，丢弃 raw response，用量无从获取；`include_raw=True` 是官方机制。真实用量（provider 计费值）比 tiktoken 估算准确（DeepSeek 计费按其自身 tokenizer）。
- **注意**：`include_raw=True` 时解析失败不再抛异常而是返回 `parsing_error`，需在 invoke_json 内显式检查并抛出，保持与原三层兜底语义一致（解析错误仍触发 plain ainvoke 降级）。
- **记录形式**：invoker 模块内 `UsageTracker`（dataclass，累计 input/output/total 与调用数）：
  - 逐调用：`invoke_json` 成功后记录 INFO 日志（label、chunk 序号可选、input/output/total tokens）
  - 按维度：`map_invoke` gather 完成后汇总该维度 tracker 并输出聚合日志
  - 报告级：service 在 `process_slot` 结束时输出该时段全部维度 + 意图分类的用量汇总
- **备选否决**：tiktoken 估算（`get_num_tokens`）— 与 DeepSeek 计费 tokenizer 不一致，观测失真。

### D7：6 维合并为 2 批 = 客户视角批 + 问题视角批

- **选择**：新增合并 Pydantic 模型（schemas.py）：
  - 批 A（客户视角）：`CustomerViewBatchResult(demand=..., sentiment=..., segmentation=...)`
  - 批 B（问题视角）：`IssueViewBatchResult(service_quality=..., product_issues=..., risk=...)`
  - 两批共用同一份 `chunks_text`（同一 transcript 切块），每 chunk 各发 1 次调用（并行），批内各维度仍走原 `_filter_evidence` / `_backfill_source_names` / 跨块合并等 reduce 逻辑（从合并结果中拆出各维度模型后复用现有流程）。
  - 合并 prompt：SYSTEM_PROMPT + 两（三）维 prompt 拼接 + 合并 schema 注入（沿用 `build_json_mode_system_prompt` 机制）。
- **分批理由（3+3 而非 6 合 1）**：代码注释已观测 DeepSeek json_mode 长输出偶发漏引号（意图分类因此限制单块输出 ~5KB）；6 维单次输出过大风险高。3 维一批把单次输出规模控制在原 6 合 1 的一半，且语义分组（客户画像 vs 问题发现）便于 prompt 撰写与结果拆解。诉求维度的跨块主题合并（`_consolidate_topics`）保持独立调用不变。
- **效果**：每 chunk 调用 6 → 2 次，transcript + system/schema 重复输入减约 2/3；并发受 Semaphore(200) 约束（D11）。
- **备选否决**：
  - 6 合 1 — 输出过大，漏引号概率高（见上）。
  - 2+2+2 三批 — 减量效果（-50%）不如 3+3（-67%）。
  - 不合并仅加日志 — 无法解决 402 余额快速消耗的根因。

### D8：合并批次的降级策略

单批调用失败（重试耗尽/校验失败）时，该批内 3 个维度整体缺失，比原单维失败影响面大。处理：`map_invoke` 已有"单 chunk 失败丢弃不阻断"语义，合并批次沿用 —— 批 A 全部 chunk 失败时 demand/sentiment/segmentation 输出为空模型（与原各维度独立失败时行为一致），日志明确记录失败批与维度。不引入批内二次拆分重试（复杂度不值当，失败概率低）。

### D9：JSON 格式约束强化（针对线上大量输出错误）

- **选择**：`build_json_mode_system_prompt` 注入的中文强约束段显式扩展为逐条规则：①输出必须且只能是一个合法 JSON 对象（`{...}` 开头结尾）；②禁止 Markdown 围栏、禁止任何解释/前后缀文本；③所有字符串必须用双引号、内部引号用 `\"` 转义、禁止裸换行；④数值/布尔不加引号；⑤数组/对象必须闭合。SYSTEM_PROMPT 与两批合并 prompt 同步强调。纠错重试（`_corrective_reinvoke`）的回灌文案沿用并保持简短。
- **为什么**：线上日志大量 `JSONDecodeError`/`OutputParserException`（DeepSeek json_mode 长输出漏闭合引号、围栏包裹）。解析错误属确定性错误不重试、直接走 plain+纠错兜底，兜底调用本身也耗 token；从 prompt 侧降低首次错误率收益最大。
- **备选否决**：增加 few-shot 完整示例 — 显著增加每次调用的输入 token，与减量目标冲突；逐条规则已足够明确。

### D10：超时扩大 10 倍 = 600/900/1200s

- **选择**：`LLM_PER_ATTEMPT_TIMEOUTS = (600, 900, 1200)`（原 60/90/120 ×10），`LLM_CLIENT_SAFETY_TIMEOUT = max + 10 = 1210s`。递增语义与重试次数不变。
- **为什么**：线上实测诉求维度（DemandAnalysisResult）单次生成 >120s，三连超时后走 plain 兜底再翻倍消耗；DeepSeek 长输出场景 120s 壁钟明显不足。扩大窗口让慢调用自然完成（结果可被使用、计费有产出），而不是反复砍掉重来（服务端已生成、客户端丢弃、白耗余额）。
- **权衡**：最坏情况单 chunk 首层 + plain 兜底全链路最长可达约 (600+900+1200)×2 ≈ 90 分钟 — 但维度合并（D7）后 chunk 总数大幅减少，且"单块失败丢弃"语义保证整体不阻塞；配合并发 200（D11）整体任务完成时间可控。

### D11：并发 50 → 200

- **选择**：`LLM_CONCURRENCY = 200`。维度合并后每 chunk 2 次调用、批内并行 + 两批并行，提高信号量上限以缩短整批耗时。
- **风险与缓解**：DeepSeek 并发限流（429）概率上升 — 429 属可重试错误，由 `invoke_with_retry` 抖动退避吸收；若线上 429 占比过高，仅需调低该常量（单点配置）。

### D12：部署层 LLM 总开关（CHAT_ANALYSIS_LLM_ENABLED）

- **选择**：`settings.CHAT_ANALYSIS_LLM_ENABLED: bool = True`（config.py）；`report_task` 以 `skip_llm = not settings.CHAT_ANALYSIS_LLM_ENABLED` 透传 `process_date`。scheduler 容器 deployment（k8s 与 deploy/kubernetes/release 两份）注入 `CHAT_ANALYSIS_LLM_ENABLED` 环境变量，改值重启即启停。
- **为什么**：不能通过删除 `LLM_API_KEY` 停用 — 该项为必填（缺失即启动失败），且 key 被客服对话/embedding 共享；置无效 key 会让调用在 401+重试+plain 兜底链路上空转（600/900/1200s 超时下极慢）。skip_llm 是既有能力：跳过意图分类与六维 LLM 分析，配对/KPI/行为数据与报告生成照常，代码能力完整保留、恢复零成本。
- **备选否决**：注释掉任务注册（连报告都不生成）；删除 key（见上，破坏启动且误伤其他 LLM 使用方）。

## Risks / Trade-offs

- [风险] 遗漏某处对 service 旧方法名的引用（外部脚本 `scripts/smoke_invoke_json.py` 调用 `_invoke_json`）→ 缓解：全局 grep `_invoke_json|_invoke_with_retry|_map_invoke|_split_transcript|_strip_code_fence|_build_json_mode_system_prompt|_corrective_reinvoke|_plain_ainvoke` 确认所有调用点，逐一改为模块函数调用；全量 pytest 验证。
- [风险] Redis 清理只在调度器启动时执行，停用后到下次部署前的窗口期任务仍会触发 → 缓解：本次改动随版本发布即生效，窗口期有限；属可接受行为（任务本身无害，只是不再需要）。
- [风险] 纯搬迁重构中意外改变重试/兜底语义 → 缓解：迁移时逐函数原样搬运（仅去 `self.`、改日志上下文来源），靠迁移后的单测（重试策略、纠错单次、并发失败隔离）守住行为。
- [权衡] `_REMOVED_TASK_IDS` 是随时间增长的"墓碑清单" → 可接受：清单极短、有注释说明恢复路径；不引入更复杂的 TTL/版本机制。
- [风险] `include_raw=True` 改变 `with_structured_output` 的解析失败语义（抛异常 → 返回 parsing_error）→ 缓解：invoke_json 内显式检查 parsing_error 并按原语义抛出，迁移单测覆盖该路径。
- [风险] 3 维合并单次输出变大，DeepSeek json_mode 漏引号概率上升 → 缓解：输出超长时现有 plain ainvoke + 纠错兜底仍兜住；若线上观测到失败率上升，可退回 2+2+2 或原 6 独立调用（合并逻辑集中在 service 一处，回退成本低）。
- [风险] 批内 3 维共享失败面（一批失败 3 维缺失）→ 缓解：与原"单维度独立失败输出空模型"行为等价，报告其余部分不受影响；日志记录失败批。
- [风险] 超时 10 倍后，真正的死请求（服务端挂起）要等 600s 才失败 → 缓解：属可接受代价——慢而能完成的调用占主因；`map_invoke` 失败隔离保证整体不阻塞；用量日志（D6）上线后可用数据再校准。
- [风险] 并发 200 触发 DeepSeek 限流（429）→ 缓解：429 走既有重试退避；常量单点可调，必要时下调。

## Migration Plan

1. 合并部署新版本调度器镜像；首次启动时 `register_tasks` 自动清理 Redis 中的 `daily_chat_summary` 残留任务。
2. 回滚策略：直接回滚镜像即可 — 旧版本会把 `daily_chat_summary` 重新注册回 Redis，任务恢复触发，无需额外操作。

## Open Questions

无。
