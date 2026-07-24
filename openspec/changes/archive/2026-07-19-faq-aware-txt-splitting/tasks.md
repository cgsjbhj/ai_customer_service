## 1. TxtStrategy 改造实现

- [x] 1.1 在 `backend/app/services/knowledge_strategies/txt_strategy.py` 顶部定义常量 `QUESTION_PREFIX = "问题:"`、`ANSWER_PREFIX = "答案:"`，`TxtStrategy.__init__` 新增参数 `max_answer_chars: int = 1500`，保留现有 `RecursiveCharacterTextSplitter` 实例用于回退与二级切分
- [x] 1.2 实现 `_is_faq(lines) -> bool`：逐行 `lstrip()` 后判定出现 `问题:` 或 `答案:` **任一**标记即视为 FAQ（与 spec scenario「无有效配对返回空」对齐；原 design 决策3「各≥1」会使「仅问题无答案」误走回退，已修正）
- [x] 1.3 实现 `_parse_faq(lines) -> List[ChunkResult]` 行级状态机：遇 `问题:` 收割上一配对并开新 question（记录 1-based 行号）；遇 `答案:` 切到 answer 缓冲；其他行追加到当前活跃缓冲（游离行归属）；末尾收割
- [x] 1.4 实现 `_split_long_answer(question, answer, line_number) -> List[ChunkResult]`：`answer` 超过 `max_answer_chars` 时复用 `RecursiveCharacterTextSplitter` 二次切分，每个子段产出 `ChunkResult`（`metadata.question` 完整、`metadata.answer`=子段、`text=question+"\n"+子段`、共享行号）；未超阈值返回单 chunk
- [x] 1.5 重写 `load_and_split`：`splitlines()` 取行 → `_is_faq` 为真走 `_parse_faq`（内部对每个配对调 `_split_long_answer`），否则回退现有 `RecursiveCharacterTextSplitter` 逻辑（`metadata` 不填 question/answer）；新增空文本守卫返回空列表

## 2. 单元测试（新增 `backend/tests/unit/test_txt_strategy.py`）

- [x] 2.1 测试 FAQ 配对切分：多组 `问题:/答案:` → 断言 chunk 数、`metadata.question/answer`、`text` 拼接、`line_number` 为 `问题:` 行号
- [x] 2.2 测试游离行归并：`答案:` 后插入非前缀行（含 `问：/答：` 变体）→ 断言归入当前 `answer`，无孤儿 chunk
- [x] 2.3 测试非 FAQ 回退：纯文章 TXT → 断言走 `RecursiveCharacterTextSplitter`，`metadata` 无 `question/answer`
- [x] 2.4 测试超长答案二级切分：构造 answer > 1500 字 → 断言多 chunk、各 `question` 完整一致、`answer` 为子段、`line_number` 共享
- [x] 2.5 测试空文件 / 仅 `问题:` 无 `答案:` / 仅 `答案:` 无 `问题:` → 断言返回空列表
- [x] 2.6 测试 CRLF（`\r\n`）换行兼容：断言前缀匹配与配对计数不受 `\r` 影响
- [x] 2.7 额外：测试问题多行续行 + 行首缩进容错（提升 `_parse_faq` 分支覆盖率）

## 3. 质量检查与回归

- [x] 3.1 `cd backend && ruff format app/services/knowledge_strategies/txt_strategy.py tests/unit/test_txt_strategy.py`（1 file reformatted, 1 unchanged）
- [x] 3.2 `cd backend && ruff check app/services/knowledge_strategies/txt_strategy.py tests/unit/test_txt_strategy.py`（All checks passed）
- [x] 3.3 `cd backend && .venv/bin/python3 -m pytest` 跑全量：**258 passed, 覆盖率 74.05% ≥ 70% 达标**。10 个失败（2×knowledge 端点契约 422 + 8×wecom 测试库数据污染）经 `git stash` 撤销本次改动后**同样失败**，确证为既有失败、非本次引入。

## 4. 实测验证与归档准备

- [x] 4.1 用示例文件 `/Users/jiso/Documents/guanmai_code/pratice/售后支持FAQ_2.txt` 本地跑：678 个 `问题:`/`答案:` → **678 个 chunk（1:1 配对）**，question/answer 填充率 100%；最长答案 350 字 < 1500 阈值，零二级切分。
- [x] 4.2 据 4.1 实测结论回填 design.md 的 Open Questions（阈值 1500 合理，保留默认）。
- [x] 4.3 用户决策「归档本次 change，10 个既有失败另开 change 修复」。执行归档。
