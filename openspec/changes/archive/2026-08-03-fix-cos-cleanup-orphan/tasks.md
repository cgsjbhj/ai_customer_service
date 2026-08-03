## 1. cos_uploader.delete_object 幂等化 (404 → success)

- [x] 1.1 `utils/cos_uploader.py` 的 `delete_object` 方法捕获 HTTP 404 (NoSuchKey)，视为成功返回；2xx 同样返回成功；仅非 404 非 2xx 错误（连接异常、5xx）保留为 `CosClientError` / `CosServiceError` 抛出
- [x] 1.2 新增单测 `tests/unit/test_cos_uploader.py`：cover ① 404 返回不抛异常 ② 204 返回不抛异常 ③ ConnectionError 仍抛异常 ④ 5xx 仍抛异常

## 2. cleanup_if_zero DB 先删 (独立 commit) + COS 后删

- [x] 2.1 `app/services/file_record_service.py` 的 `cleanup_if_zero` 重排：锁内双检后先 `physical_delete` + `await db.commit()`（独立提交），再 `get_cos_uploader().delete_object(record.file_key)`；COS 删失败降级为 ERROR 日志 + 返回 False（不抛异常，不 mark_pending）
- [x] 2.2 更新 docstring：步骤 5 改写为 "DB 物理删 + 独立 commit → COS 删"，`:return:` 语义更新（True = DB+COS 均删成功；False = 未删或 COS 删失败）；补充说明"本函数内部提交 file_record 的物理删除，调用方不应再对该行执行 rollback"
- [x] 2.3 移除 `cleanup_if_zero` 方法体内 COS 异常处理中的 `mark_pending_delete` 调用（COS 删失败不再 mark_pending，因 DB 行已删、pending 已无挂载目标；对象残留由日志/lifecycle 兜底）

## 3. 调用方 commit 时序适配

- [x] 3.1 `app/services/knowledge_service.py` 的 `delete_knowledge`：确认 `cleanup_if_zero` 返回后不再额外 `await db.commit()（当前 line 409 的 cleanup commit 需审计：cleanup_if_zero 内部已 commit file_record 行，调用方仅需 commit 自身的 Knowledge 删除 + decrement_ref 事务）
- [x] 3.2 `scheduler/file_cleanup/cleanup_task.py`：`cleanup_if_zero` 返回后不再 `await db.commit()`（当前 line 50-53 的独立 commit 与 cleanup_if_zero 内部 commit 重复），改为 `await cleanup_if_zero(db, record.id); if deleted: ok_count += 1`
- [x] 3.3 `scheduler/chat_sync/cleanup_expired_task.py`：`cleanup_if_zero` 返回后不再 `await session.commit()`（当前 line 88-89 的独立 commit 与 cleanup_if_zero 内部 commit 重复），改为 `deleted = await cleanup_if_zero(session, fid); if deleted: cos_deleted += 1`
- [x] 3.4 所有调用方 commit 时序审计通过

## 4. 测试

- [x] 4.1 更新 `tests/unit/test_file_record_service.py`：适配 cleanup_if_zero 新流程（DB 先删 + 独立 commit → COS 后删）；cover COS 删失败降级日志非抛异常；移除 token None 的 mark_pending 断言（若流程已简化）
- [x] 4.2 更新 `tests/integration/test_chat_cleanup.py`：验证 cleanup_if_zero 内部 commit 后调用方不再重复 commit；验证 COS 404 幂等链路
- [x] 4.3 更新 `tests/integration/test_knowledge.py`：验证 delete_knowledge 路径的 cleanup 时序

## 5. 回归与规范

- [x] 5.1 `ruff format . && ruff check .` 无错误
- [x] 5.2 `pytest --cov=app --cov-fail-under=70` 全量通过（基线：482 passed, 11 已知 wecom+kb_repo 失败）
- [x] 5.3 新文件 / 修改文件带项目注释头 + Sphinx docstring + `typing` 类型注解；无 `list`/`dict`/`X|None` 裸类型
