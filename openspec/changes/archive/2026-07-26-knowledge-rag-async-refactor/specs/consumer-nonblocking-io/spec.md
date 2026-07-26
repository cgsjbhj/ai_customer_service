# consumer-nonblocking-io Specification

> 本 change 新增能力:约束异步消费者的事件循环不得被同步阻塞 IO 独占。知识库导入/检索链路的 embedding 与 Qdrant 调用必须通过 async 客户端非阻塞完成,确保跨队列并发。

## ADDED Requirements

### Requirement: 异步消费者的事件循环不得被同步阻塞 IO 独占

在异步消费者(`BaseConsumer` 子类的 `process_message` 及其调用链)内调用外部 IO(向量化 API、向量库)时,系统 SHALL 使用 async 客户端并以 `await` 完成,**MUST NOT** 在事件循环线程直接调用同步阻塞客户端(`openai.OpenAI` / `qdrant_client.QdrantClient`)。

#### Scenario: 知识库导入期间 AgentTask 队列可并发推进

- **GIVEN** 知识导入消费者正在处理一个含 678 条 FAQ 的导入任务(向量化耗时约 28s)
- **WHEN** 同一进程的 AgentTask 消息在同一个事件循环内到达
- **THEN** AgentTask 的处理在知识导入完成前即可被调度执行
- **AND** 知识导入最终成功完成,结果(total/success/skipped)与同步版一致

#### Scenario: 知识库链路的 IO 调用均经 async 客户端

- **WHEN** 知识库导入或检索链路调用向量化或向量存储
- **THEN** 调用经 `await embed_texts(...)` / `await embed_text(...)` / `await qc.upsert(...)` 完成
- **AND** 调用栈中不存在同步 `OpenAI` / `QdrantClient` 的直接阻塞调用

### Requirement: 向量化服务与向量库客户端 async 化

`embedding_service.embed_texts` 与 `embedding_service.embed_text` SHALL 为 `async` 函数且基于 `AsyncOpenAI`;`core/qdrant.py` SHALL 提供 `AsyncQdrantClient` 单例,其 collection 初始化 SHALL 在事件循环内惰性完成。实现 **MUST** 保留 `embed_texts` 的 batch≤10 分批语义与结果顺序一致性。

#### Scenario: embed_texts 仍按 batch≤10 分批且顺序一致

- **GIVEN** 对 678 条文本调用 `await embed_texts(texts)`
- **THEN** 内部按每批不超过 10 条,分多次 `await` async 客户端
- **AND** 返回 678 个向量,顺序与入参一一对应

#### Scenario: qdrant 客户端单例在事件循环内惰性初始化

- **WHEN** 首次调用 `await get_qdrant_client()`
- **THEN** 在事件循环内构造 `AsyncQdrantClient` 并完成 collection 校验/创建
- **AND** 后续调用复用同一单例,不重复构造
