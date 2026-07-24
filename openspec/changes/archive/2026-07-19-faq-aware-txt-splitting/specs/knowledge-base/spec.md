## MODIFIED Requirements

### Requirement: 文件格式支持

系统 SHALL 支持三种文件格式的上传与解析：TXT（`.txt`）、CSV（`.csv`）、Excel（`.xlsx`）。新增格式只需添加新的 `KnowledgeStrategy` 实现。

`TxtStrategy` SHALL 采用 **FAQ 结构感知切分**：以严格匹配的 `问题:`（半角冒号）作为一条新知识的起点，紧随其后的 `答案:`（半角冒号）内容作为该知识的答案，直至遇到下一个 `问题:` 为止。系统 SHALL 在检测不到任何 `问题:`/`答案:` 结构时回退到通用字符切分。系统 SHALL 对超过长度阈值的答案执行二级切分，且每个子段 MUST 继承同一 `question`。

#### Scenario: 上传 TXT 文件（FAQ 配对切分）

- **GIVEN** 一个 UTF-8 编码的 TXT 文件，包含多组以 `问题:` 和 `答案:` 标记的问答对
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 每一组「问题 + 答案」配对对应一个 `TextChunk`
- **AND** 该 `TextChunk.metadata` 包含 `question`（`问题:` 后的文本）与 `answer`（`答案:` 后的文本）
- **AND** `TextChunk.text` 为完整问答拼接文本，`line_number` 为该 `问题:` 所在行号

#### Scenario: 上传 TXT 文件（答案区域内游离行归入当前答案）

- **GIVEN** 一个 TXT 文件中，某条 `答案:` 之后、下一个 `问题:` 之前存在不以 `问题:` 或 `答案:` 开头的游离行（如多行答案续行、`问：`/`答：` 变体内容等）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 这些游离行不单独成段，而是追加归入当前答案的 `answer` 字段
- **AND** 不会产生没有 `question` 的孤儿 chunk

#### Scenario: 上传 TXT 文件（非 FAQ 结构回退字符切分）

- **GIVEN** 一个 TXT 文件全文不包含任何 `问题:` 或 `答案:` 标记（如普通文章、说明书）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 系统回退到 `RecursiveCharacterTextSplitter` 按字符切分
- **AND** 返回的每个 `TextChunk.metadata` 不包含 `question`/`answer` 字段

#### Scenario: 上传 TXT 文件（超长答案二级切分）

- **GIVEN** 一个 TXT 文件中某条答案长度超过二级切分阈值
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 该 Q-A 对被切分为多个 `TextChunk`
- **AND** 每个 `TextChunk.metadata.question` 保持完整不变
- **AND** 每个 `TextChunk.metadata.answer` 为切分后的子段落
- **AND** `TextChunk.text` 为「完整 question + 子段落 answer」的拼接

#### Scenario: 上传 TXT 文件（空文件或无有效配对）

- **GIVEN** 一个 TXT 文件为空，或仅含 `问题:` 但无对应 `答案:`（反之亦然）
- **WHEN** 系统调用 `TxtStrategy.load_and_split()`
- **THEN** 返回空列表，不产生半截 chunk

#### Scenario: 上传 CSV 文件（普通模式）

- **GIVEN** 一个 CSV 文件，每行一列或多列数据
- **WHEN** 系统调用 `CsvStrategy.load_and_split()`（非问答对模式）
- **THEN** 返回的每个 `TextChunk.text` 为整行的逗号拼接值

#### Scenario: 上传 CSV 文件（问答对模式）

- **GIVEN** 一个 CSV 文件，包含 `question` 和 `answer` 两列
- **WHEN** 系统调用 `CsvStrategy.load_and_split()`（问答对模式）
- **THEN** 返回的每个 `TextChunk.metadata` 包含 `question` 和 `answer`，`text` 为 `question` 列的值

#### Scenario: 上传 Excel 文件

- **GIVEN** 一个 `.xlsx` 文件，每行一条数据
- **WHEN** 系统调用 `ExcelStrategy.load_and_split()`
- **THEN** 返回的每个 `TextChunk.text` 为当前行各列值的拼接，`line_number` 为 Excel 行号
