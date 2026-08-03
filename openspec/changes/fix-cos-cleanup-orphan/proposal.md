## Why

`cleanup_if_zero` 当前执行顺序为「锁内双检 → COS `delete_object` → DB `physical_delete`」。若 COS 删成功但 DB 行删失败（如瞬时 DB 抖动），会产生「COS 对象已删 / DB 行还在」的孤儿。后续同 md5 上传 `find_by_md5` 命中该孤儿 → 误复用已不存在的 COS key → 静默损坏（download_bytes 404，导入 / 读取失败且无明确告警）。

简单重排（DB 先删后 COS 删）无效：`physical_delete` 在调用方事务内，COS 删是网络 IO 不可回滚；COS 删失败则反向孤儿「DB 已删 / COS 对象还在」对象泄漏。两种顺序各单向孤儿，单纯换序治标不治本。chat-image-to-cos 中已将此风险记为已知边界（B1→b，落 memory `cos-cleanup-cos-then-db-failure`），现作为独立 change 排期修复。

## What Changes

- **拆事务**：`cleanup_if_zero` 改为「先 `physical_delete` + 独立 `commit` → 再 COS `delete_object`」
  - DB 行先于 COS 对象被确认删除；若 COS 删失败，对象残留但 DB 行已无 → 对象泄漏（可检测、可重试），优于静默损坏
  - 三个调用方（`delete_knowledge` / `cleanup_task` / `cleanup_expired_task`）当前 commit 时序需适配
- **`delete_object` 幂等化**：删已删对象（HTTP 404）视为成功
  - 否则 cleanup_task 兜底重试会无限循环（pending→重试→404→重新pending→...）
  - **BREAKING**：调用方 `get_cos_uploader().delete_object(key)` 的语义从「可能抛 404」变为「404=成功，仅抛连接/服务端错误」

## Capabilities

### New Capabilities

_(无新能力，均为对既有 file-record 清理流程的修复)_

### Modified Capabilities

- `file-record`: `cleanup_if_zero` 的执行顺序与 `delete_object` 的幂等语义。DB 行删除在 COS 对象删除之前完成且提交于独立事务；`delete_object` 对 404 返回视为已删（幂等）。

## Impact

| 层 | 影响 |
|---|---|
| `app/services/file_record_service.py` | `cleanup_if_zero` 核心流程重排 |
| `utils/cos_uploader.py` | `delete_object` 幂等化（404 → success） |
| `app/services/knowledge_service.py` | `delete_knowledge` 中 cleanup_if_zero 的 commit 时序适配 |
| `scheduler/chat_sync/cleanup_expired_task.py` | 调用方 commit 时序适配 |
| `scheduler/file_cleanup/cleanup_task.py` | 调用方 commit 时序适配 |
