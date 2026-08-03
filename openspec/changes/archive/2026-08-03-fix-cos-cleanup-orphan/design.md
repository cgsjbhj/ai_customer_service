## Context

`cleanup_if_zero`（`app/services/file_record_service.py`）是 file_record 归零清理的核心函数，当前顺序为「锁内双检 → COS `delete_object` → DB `physical_delete`（调用方 commit）」。若 COS 删除成功但 DB `physical_delete` 抛异常（瞬时 DB 抖动），产生「COS 对象已删 / DB 行还在」的孤儿 → `find_by_md5` 命中孤儿 → 同 md5 再上传误复用已不存在的 COS key → 静默损坏。chat-image-to-cos 复审（2026-08-03）将此标记为 B1 已知边界，现独立 change 排期修复。

三个调用入口：`knowledge_service.delete_knowledge`、`scheduler/chat_sync/cleanup_expired_task`、`scheduler/file_cleanup/cleanup_task`。每个都有独立 commit 逻辑，chat-image-to-cos 已将后两个对齐（A1 修复 ok_count）。

## Goals / Non-Goals

**Goals:**
- 消除静默损坏：确保 DB 行删与 COS 对象删的一致性在可检测的失效模式下退化（对象泄漏，而非行残留学对象已无）
- `delete_object` 幂等化：404 视为已删，避免 cleanup_task 重试死循环
- 三个调用方事务边界重新验证

**Non-Goals:**
- 强事务一致性（无 2PC，不在引入外部协调器）
- 处理同 md5 跨日重传的 COS key 差异回收问题（那属 TOCTOU 另一面，见 `cos-cleanup-toctou-known-boundary`）
- ref_count 语义 / upload_source 枚举变更（已在 chat-image-to-cos 完成）

## Decisions

### Decision 1: DB 先删 (独立 commit) → COS 后删

**选择**：`physical_delete` + `await db.commit()` → `delete_object`。

**为什么**：
- **静默损坏 > 可检测泄漏**：COS 对象残留（对象计数工具可发现） ≥ 行在而对象无（find_by_md5 命中 → 下载 404，用户无明确告警）
- **DB 操作更快更可靠**：PG 事务提交是 ms 级本地操作；COS 是网络 IO（可能 100ms+ 甚至超时）。先确认本地干净再做远程操作，减少了「远端成功/本地失败」的不对称窗口
- **cleanup_task 兜底失效的处理**：此种顺序下 COS 删失败 → 对象残留，可接受（存储计费影响微；COS lifecycle policy 可兜底）

**替代方案 (拒绝)**：
- 简单换序（DB 先删但仍在调用方事务内）：cos 删失败 → rollback 连 DB 删一起回滚 → 一致，但 cos 删是网络 IO，不可回滚。实际效果：rollback 时 cos 对象可能已被删除（远端生效），DB 行恢复，变成反向孤儿。
- SAGA / 补偿事务：引入补偿日志 + 重试队列 → 过重，当前概率窗口极窄（COS 删成功后 DB commit 前恰好 DB 故障）

### Decision 2: delete_object 对 404 幂等

**选择**：`cos_uploader.delete_object()` 捕获 HTTP 404 并视为成功返回，不抛异常。

**为什么**：
- 配合 Decison 1（DB 先删）：若 cleanup_if_zero 上次已 COS 删成功但某种原因再次被调（如 pending 残留），第二次调 delete_object 得到 404，应视为已达成
- 避免 cleanup_task 死循环：当前 pending→cleanup_if_zero→异常→mark_pending→pending 循环，若 404 仍抛异常，死循环不破
- `cos_uploader` 是共享组件（knowledge import + chat-image 都用），404 幂等化对所有调用方安全

**影响范围**：仅 `delete_object` 一个方法（被 `cleanup_if_zero` / `cleanup_expired_task` / 手动清理脚本复用），不影响 `upload_bytes` / `download_bytes`。

### Decision 3: cleanup_if_zero 内部自己 commit DB 行

**选择**：`physical_delete` 后立即 `await db.commit()` 再删 COS。

**为什么**：DB 行删必须脱离调用方事务独立提交，否则 COS 删失败时调用方 rollback 会恢复 DB 行 → 反向孤儿。

**调用方适配原则**：
- `cleanup_if_zero` 返回值语义不变（`bool`：True=全删成功，False=未删或部分删）
- 调用方在 `cleanup_if_zero` 返回后不再需要额外 commit 该 DB 行（已内部 commit）
- 调用方的事务（如 `delete_knowledge` 删 Knowledge 行）仍需独立 commit

## Risks / Trade-offs

- **[Risk] COS 删除失败 → 对象泄漏**：`delete_object` 抛非 404 异常时 COS 对象残留。Mitigation: 记录 ERROR 日志含 file_key + file_record_id；COS bucket 配置 lifecycle policy 定期清理过期对象；运维可手动扫描日志对账。
- **[Risk] cleanup_if_zero 内部 commit 打破调用方事务边界**：引入隐性契约（调用方在 cleanup_if_zero 返回后不能 rollback DB 行）。Mitigation: 更新 docstring 说明 "本函数内部提交 file_record 的物理删除，调用方不应再对该行执行 rollback"；所有三个调用方需在该 change 内审计确认。
- **[Risk] COS key 日期间隔**：`cos_uploader._make_key` 含日期（`{module}/{date}/{md5}-{file_name}`），同 md5 隔天上传会有不同 key。孤儿 key 若残留，同一 md5 次日的上传因 `find_by_md5` 命中旧 day 的 file_key 而误用旧 key。Mitigation: 非此 change 范围（TOCTOU 面，见 cos-cleanup-toctou-known-boundary），本 change 改善 DB/COS 一致性后此风险也受益（更少孤儿行产生）。

## Migration Plan

1. **cos_uploader.delete_object 幂等化**：单文件改，向后兼容（404 从抛异常变为返回成功），不做任何调用方修改
2. **cleanup_if_zero 拆事务 + DB 先删**：核心重排，三个调用方逐一审计 commit 时序
3. **更新 test**：
   - unit: `test_file_record_service.py`（cover DB 先删 + COS 幂等）
   - unit: `test_cos_uploader.py`（cover 404 幂等）
   - integration: `test_chat_cleanup.py`（端到端验证孤儿消除）
   - integration: `test_knowledge.py`（delete_knowledge 路径）
4. **全量回归**：`pytest --cov=app --cov-fail-under=70`（chat-image-to-cos 后的基线：480 passed, 11 已知失败）
5. **Deploy**：无数据迁移，仅代码变更；回滚策略为重新部署旧版本代码

## Open Questions

- 是否需要在 COS bucket 配 lifecycle policy 作为兜底（当前未配置）？
- 是否需要在 `cleanup_task` 日志里输出「COS 删失败/对象泄漏」的计数指标（当前仅 `ok_count` 与 `len(pending)`）？
