## Why

当前 TXT 导入策略 `TxtStrategy` 使用 `RecursiveCharacterTextSplitter` 按固定字符数（`chunk_size=500`）硬切，既不识别 FAQ 文件中 `问题:`/`答案:` 的天然语义边界，也不提取 `question`/`answer` 结构化字段。后果：FAQ 类知识（如 `售后支持FAQ_2.txt`，约 1000+ 个 Q-A 对）被腰斩、问与答被拆进不同 chunk、语义断裂；且与已实现字段提取的 `ExcelStrategy` / `CsvStrategy`（问答对模式）行为不一致，召回质量与前端结构化展示均受损。现有 `knowledge-base` spec 中 TXT scenario 描述（"每行一条知识"）也与当前实现脱节，本次一并修正。

## What Changes

- 改造 `TxtStrategy.load_and_split()` 为 **FAQ 结构感知切分**：严格匹配 `问题:` / `答案:`（半角冒号）前缀，一个「问题 + 其答案」配对作为一个 chunk。
- 每个 FAQ chunk 的 `metadata` 填充 `question` 与 `answer`（对齐 Excel / Csv 问答对模式），`text` 为完整 Q-A 拼接文本，用于向量化。
- 答案区域内的**游离行**（非 `问题:`/`答案:` 开头，例如示例中 `问：/答：` 变体、多行答案续行）归入当前 answer，不单独成段。
- **检测不到任何 `问题:`/`答案:` 结构时**，回退到现有 `RecursiveCharacterTextSplitter` 行为，兼容普通文章/说明书类 TXT。
- **超长 Q-A 对**（answer 超过阈值）做二级切分：question 完整保留，answer 用 splitter 二次切分，每个子 chunk 继承同一 question。
- `line_number` 精确化为 FAQ 配对的起始行号（取代当前 `text.find` 近似估算）。
- **BREAKING**：TXT 导入的切分粒度与字段填充行为改变——历史 TXT 数据若需对齐新规则需重新导入（MD5 会变化）。

## Capabilities

### New Capabilities
<!-- 本次不引入新能力，仅改造既有 knowledge-base -->

### Modified Capabilities
- `knowledge-base`: 「文件格式支持」需求下 TXT 的解析行为变更——由「每行/按字符硬切一段、不提取字段」改为「FAQ 配对切分 + `question`/`answer` 字段提取 + 非 FAQ 回退 + 超长答案二级切分」。

## Impact

- **代码**：`backend/app/services/knowledge_strategies/txt_strategy.py`（重写 `load_and_split`，引入 FAQ 解析与回退/二级切分逻辑）。
- **测试**：`backend/tests/` 下新增/补充 `TxtStrategy` 单元测试，覆盖 FAQ 配对、游离行归并、非 FAQ 回退、超长答案二级切分、空文件、异常前缀等场景。
- **下游零改动**：`knowledge_service.execute_import` 已消费 `chunk.metadata["question"]`/`["answer"]`，Qdrant payload 与 PG schema 均不变。
- **数据**：历史已导入的 TXT 知识若要套用新规则需重新导入（新旧 MD5 不同，会被视为新数据，不会误去重）。
