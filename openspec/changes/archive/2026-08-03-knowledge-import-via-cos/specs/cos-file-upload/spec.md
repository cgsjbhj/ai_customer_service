## ADDED Requirements

### Requirement: COSFileUploader 支持字节流下载

系统 SHALL 提供 `download_bytes` 异步方法，接收 COS 对象 `key` 参数，返回对象内容的 `bytes`。该方法 SHALL 通过 `asyncio.to_thread` 将同步 COS SDK（`get_object`）调用隔离到线程池执行，不阻塞事件循环。

#### Scenario: 下载已存在对象返回字节流

- **WHEN** 调用 `download_bytes(key="ai-customer-service/knowledge-import/2026-08-02/xxx.csv")`
- **THEN** 返回该对象的完整字节内容（与上传时一致）

#### Scenario: 下载不存在的对象抛出异常

- **WHEN** 调用 `download_bytes(key="nonexistent/key")`
- **THEN** 抛出 COS SDK 异常（`CosServiceError`，404）

#### Scenario: 下载不阻塞事件循环

- **WHEN** 一个 `download_bytes` 与一个 `upload_bytes` 并发执行
- **THEN** 各自在线程池中独立执行，事件循环不被冻结

### Requirement: COSFileUploader 支持删除对象

系统 SHALL 提供 `delete_object` 异步方法，接收 COS 对象 `key` 参数，物理删除该对象。该方法 SHALL 通过 `asyncio.to_thread` 将同步 COS SDK（`delete_object`）调用隔离到线程池执行，不阻塞事件循环。

#### Scenario: 删除已存在对象

- **WHEN** 调用 `delete_object(key="ai-customer-service/knowledge-import/2026-08-02/xxx.csv")` 且该对象存在
- **THEN** COS 中该对象被删除，方法正常返回

#### Scenario: 删除操作不阻塞事件循环

- **WHEN** `delete_object` 被调用
- **THEN** 同步 SDK 调用经 `asyncio.to_thread` 隔离，事件循环不被冻结
