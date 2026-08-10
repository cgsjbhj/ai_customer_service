## MODIFIED Requirements

### Requirement: cleanup_if_zero 执行顺序 (DB 先删后 COS 删)

`cleanup_if_zero` SHALL 在锁内双检确认 ref_count <= 0 后，先物理删除 `file_record` 行（`physical_delete`）并独立提交（`await db.commit()`），再执行 COS 对象删除（`get_cos_uploader().delete_object(record.file_key)`）。DB 行删除与 COS 对象删除 SHALL NOT 在同一事务内：DB 删先行提交，COS 删在事务外。physical_delete 失败 SHALL 向上抛异常且不删 COS 对象；COS 删失败 SHALL 记录日志告警且不抛异常（cos_uploader.delete_object 已幂等化，见下一条要求）。

#### Scenario: COS 删除成功 (正向)

- **WHEN** `cleanup_if_zero` 的 DB `physical_delete` + `commit` 成功, COS `delete_object` 也返回成功 (2xx 或 404)
- **THEN** DB 行已物理删, COS 对象已删或不存在, 返回 True

#### Scenario: COS 删除失败后对象残留可检测

- **WHEN** DB `physical_delete` + `commit` 成功, 但 COS `delete_object` 抛非 404 / 2xx 异常 (如 ConnectionError)
- **THEN** DB 行已不可逆删除, COS 对象残留下存储桶
- **AND** 系统记录 ERROR 日志 (含 `file_key` 与 `file_record_id`), 不向上抛异常, 返回 False

#### Scenario: DB 物理删失败整体回滚

- **WHEN** `physical_delete` 抛异常 (如 DB 瞬时不可用)
- **THEN** DB 行未被删除, COS 对象未被删除
- **AND** 异常向上传播供调用方 (`delete_knowledge` / `cleanup_task` / `cleanup_expired_task`) 的事务回滚处理

### Requirement: delete_object 对已删对象幂等 (404 视为成功)

`cos_uploader.delete_object(key)` SHALL 对 COS 返回 HTTP 404 (NoSuchKey) 视为操作已达成 (对象已不存在), 不抛异常、不重试。HTTP 2xx 同样视为成功。仅非 404 非 2xx 的错误 (如网络断开、服务端 5xx) SHALL 作为 `CosClientError` 或 `CosServiceError` 向上抛出。

#### Scenario: 已删对象返回 404 视为成功

- **WHEN** `delete_object(key)` 收到 HTTP 404 NoSuchKey
- **THEN** 方法正常返回不抛异常
- **AND** `cleanup_task` 兜底扫描不会因 404 进入 `pending → cleanup_if_zero → 404 → mark_pending → pending` 死循环

#### Scenario: 正常删除返回 2xx

- **WHEN** `delete_object(key)` 收到 HTTP 204 No Content 或其他 2xx
- **THEN** 方法正常返回不抛异常

#### Scenario: 连接/服务端错误仍抛异常

- **WHEN** `delete_object(key)` 因网络连接断开或 COS 返回 HTTP 5xx
- **THEN** 方法抛 `CosClientError` 或 `CosServiceError`, 供调用方 `try/except` 处理
