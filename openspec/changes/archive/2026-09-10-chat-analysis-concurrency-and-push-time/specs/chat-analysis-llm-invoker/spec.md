## MODIFIED Requirements

### Requirement: 并发 map_reduce 分块调用

`map_invoke` SHALL 使用 `asyncio.Semaphore`（并发上限 15）对每个文本块并发调用 `invoke_json`；单块失败 SHALL 记录日志后丢弃该块，不阻断其他块；返回结果 SHALL 仅含成功块且顺序与输入一致。

#### Scenario: 单块失败不影响其他块

- **WHEN** 3 个文本块中第 2 块调用失败
- **THEN** 返回第 1、3 块的结果，顺序与输入一致，第 2 块失败被记录为 WARNING

#### Scenario: 并发受信号量限制

- **WHEN** 传入 300 个文本块
- **THEN** 任意时刻最多 15 个 `invoke_json` 调用在执行
