## Context

知识库导入采用策略模式：`get_strategy(ext)` → `TxtStrategy / CsvStrategy / ExcelStrategy`，三者均实现 `load_and_split(content, file_name) -> List[ChunkResult]`，由 `knowledge_service.execute_import` 消费——它已经从 `chunk.metadata` 读取 `question` / `answer` 写入 PG（`knowledge_service.py:114-115`），Qdrant payload 不依赖这两个字段。

当前 `TxtStrategy` 是唯一「只切不提取」的策略：用 `RecursiveCharacterTextSplitter(chunk_size=500, overlap=50)` 按字符硬切，`metadata` 恒为空。而 `ExcelStrategy` / `CsvStrategy`（问答对模式）都已正确填充 `question`/`answer`。本次改造让 TXT 对齐其余两者的结构化能力，并针对 FAQ 文件（`问题:`/`答案:` 配对）做语义感知切分。

下游契约不变，改动**收敛在单文件** `txt_strategy.py` + 配套测试。

## Goals / Non-Goals

**Goals:**
- TXT 导入能识别 `问题:`/`答案:` FAQ 结构，按「一问一答」配对切分并提取 `question`/`answer` 字段。
- 非 FAQ 文件自动回退字符切分，保持原有通用能力。
- 超长答案二级切分，避免单条 embedding 输入过长劣化召回。
- 行号精确到 FAQ 起始行，取代当前 `text.find` 近似估算。

**Non-Goals:**
- 不改造 CSV / Excel 策略。
- 不改 `knowledge_service`、PG schema、Qdrant payload、导入端点。
- 不引入前端/配置 UI；阈值通过类参数暴露，不做动态配置。
- 不做召回层去重/聚合（二级切分产生的同 question 多记录由 MD5 自然区分）。

## Decisions

### 决策 1：解析算法用「行级状态机」，而非正则或 langchain HeaderSplitter

逐行扫描，维护 `current_question` / `current_answer` 两个缓冲与「是否已进入 answer」标志：

- 行首去空白后以 `问题:` 开头 → 收割上一个配对（若有），开启新 `current_question`，记录该行号为 `line_number`。
- 行首去空白后以 `答案:` 开头 → 置「已进入 answer」，后续内容写入 `current_answer`。
- 其他行 → 追加到当前活跃缓冲（已进入 answer 则进 answer，否则进 question）。
- 文件末尾 → 收割最后一个配对。

**备选**：①正则 `re.split(r"(?=^问题:)", ...)` 切块——跨行答案与游离行归属难处理、行号难追踪；②langchain `HeaderTextSplitter`——要求 Markdown 风格标题，定制成本高。状态机 O(n)、行号天然可得、游离行归属精确，胜出。

### 决策 2：前缀严格匹配 `问题:` / `答案:`（半角冒号）

模块常量 `QUESTION_PREFIX = "问题:"`、`ANSWER_PREFIX = "答案:"`，行首 `lstrip()` 后 `startswith` 判定。仅匹配半角冒号，**不**兼容全角 `：` 与 `问：`/`答：`/`Q:`/`A:` 等变体——后者按游离行规则归入当前 answer（这正是示例第 555-556 行 `问：/答：` 的处理路径）。

**取舍**：严格匹配牺牲了对全角冒号 FAQ 的识别，换得不误判普通文本中的 `问/答` 字样。用户已明确选择此方向。

### 决策 3：FAQ 结构判定 = 出现 `问题:` 或 `答案:` 任一标记

逐行扫描，行首 `lstrip()` 后命中 `问题:` 或 `答案:` **任一**即视为 FAQ 模式，走状态机；全文无任何标记才回退 `RecursiveCharacterTextSplitter`（保留 splitter 参数 `chunk_size=500, overlap=50`）。无效配对（有问无答/有答无问）由 `_parse_faq` / `_split_long_answer` 过滤为空列表，从而满足 spec scenario「仅 `问题:` 无 `答案:` → 返回空」。

**与初稿差异**：初稿曾要求「问/答各 ≥1 次才判 FAQ」以降低普通文章误触发概率；但该判定会使「仅 `问题:` 无 `答案:`」走回退字符切分产生 chunk，违反 spec scenario 2.5。spec 是契约优先，故改为「任一标记即 FAQ」。「严格半角冒号 + 行首匹配」已大幅压缩普通文章误判空间（行首恰好为 `问题:`/`答案:` 极罕见），可接受。

### 决策 4：超长答案二级切分

阈值 `max_answer_chars: int = 1500`（类参数，默认 1500，约 2k-3k token，为 text-embedding-v3 输入留余量且避免召回质量下降）。当某配对 `answer` 长度 > 阈值：

- 仅对 `answer` 复用 `RecursiveCharacterTextSplitter(chunk_size=500, overlap=50)` 二次切分。
- 每个子段产出一个 `ChunkResult`：`metadata.question` 完整不变、`metadata.answer` 为子段、`text = question + "\n" + answer_sub`、`line_number` 共享该 `问题:` 行号。
- `answer` 未超阈值 → 单 chunk。

### 决策 5：`text` 拼接格式 = `question + "\n" + answer`（不带前缀）

`ChunkResult.text`（即 DB `original_text` 与向量化输入）用纯内容拼接，**不带** `问题:`/`答案:` 前缀——前缀是固定噪声，会稀释向量语义。结构化展示由 PG 的 `question`/`answer` 字段承担。MD5 去重基于此 `text`。

### 决策 6：行号语义

- FAQ 模式：`line_number` = `问题:` 所在行（1-based，`splitlines()` 计数），二级切分子段共享同一行号便于溯源。
- 回退模式：保留现有 `text.find` 近似估算逻辑不变。

### 决策 7：换行处理用 `splitlines()`

兼容 `\n` / `\r\n` / `\r`，避免 Windows 文件因 `\r` 残留导致前缀匹配失败（`startswith("问题:")` 不会被行首 `\r` 干扰）。

## Risks / Trade-offs

- **[风险] 文章类 TXT 偶发 `问题:`/`答案:` 字样误触发 FAQ 模式** → 缓解：「行首 `lstrip()` + 严格半角冒号」使普通文章行首恰好命中极罕见；即便误判，结果仍可读，仅切分粒度变化。
- **[风险] 二级切分使同一 question 产生多条向量，召回可能返回同义重复** → 缓解：MD5 保证不同子段为不同记录；召回层聚合属 Non-Goal，本次不做。
- **[风险] question 多行场景下游离行归属错乱** → 缓解：状态机明确——未进入 answer 时游离行进 question，进入后进 answer；测试覆盖该分支。
- **[权衡] 严格半角冒号** → 无法识别全角 `问题：` 或 `Q:/A:`，这是用户明确接受的取舍。
- **[权衡] 阈值 1500 为经验值** → 作为类参数暴露，apply 后用示例文件 `售后支持FAQ_2.txt` 验证召回效果再定稿。

## Migration Plan

- **无 schema 迁移**：PG / Qdrant 结构不变。
- **历史数据**：已导入 TXT 知识若需套用新规则，删除后重新上传（新旧 `text` 不同 → MD5 不同 → 视为新数据，不会误去重或冲突）。
- **回滚**：`git revert` `txt_strategy.py` 即可恢复旧 `RecursiveCharacterTextSplitter` 行为，无外部依赖。

## Open Questions

- ~~`max_answer_chars=1500` 是否最优？~~ **[已验证 2026/7/20]** 用示例文件 `售后支持FAQ_2.txt`（678 个 FAQ 对）实测：最长答案仅 350 字，1500 阈值下零二级切分，chunk 数与 FAQ 对数 1:1（678:678），question/answer 填充率 100%。阈值对 FAQ 类文件足够宽松，保留默认 1500；若未来导入超长说明书类答案再评估。
- ~~二级切分子段是否需要 overlap？~~ **[已验证]** 示例文件未触发二级切分；单元测试 `test_long_answer_secondary_split` 已用构造数据验证切分逻辑（复用默认 `overlap=50`），保留现状。
