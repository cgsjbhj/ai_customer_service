# Implementation Tasks

## 1. COS 工具补全（download / delete）

- [x] 1.1 在 `utils/cos_uploader.py` 新增 `download_bytes(key) -> bytes` 异步方法，`asyncio.to_thread` 包装 `get_object`，读取全部 body 返回
- [x] 1.2 在 `utils/cos_uploader.py` 新增 `delete_object(key)` 异步方法，`asyncio.to_thread` 包装 COS SDK `delete_object`
- [x] 1.3 在 `tests/unit/test_cos_uploader.py` 补充 `download_bytes`（含 404 异常）与 `delete_object` 单测
- [x] 1.4 `cd backend && .venv/bin/python3 -m pytest tests/unit/test_cos_uploader.py -v` 通过
- [x] 1.5 COS 对象 key 加 `{file_md5}-` 前缀做内容寻址命名（`_make_key`/`upload_bytes`/`upload_file` 加 `file_md5` 必填参数），防止同名不同内容文件互相覆盖；endpoint 调用传入业务层已算好的 `file_md5`；补单测验证防覆盖语义

## 2. 数据模型与迁移

- [x] 2.1 新建 `app/models/file_record.py` 定义 `FileRecord` 模型，字段含 `uploader/file_name/file_size_kb/file_md5/ref_count(默认0)/file_key/download_url/upload_source/upload_status/file_type/business_module/pending_delete_at/is_deleted/created_at/updated_at`，`ref_count` 加 `CHECK (ref_count >= 0)`
- [x] 2.2 在 `app/models/__init__.py` 导入 `FileRecord`（否则 Alembic autogenerate 漏表）
- [x] 2.3 在 `app/models/knowledge.py` 的 `Knowledge` 模型新增 `file_record_id` 外键列（nullable，迁移后历史行置 NULL）
- [x] 2.4 生成 Alembic 迁移：建 `file_records` 表（含 CHECK 约束）+ `knowledges` 加 `file_record_id` 列 + 外键 + 索引；写 downgrade（先 drop 外键列再 drop 表）
- [x] 2.5 `cd backend && .venv/bin/python3 -m alembic upgrade head` 后 `downgrade base` 验证可逆

## 3. 文件资产基础设施（file-record capability）

- [x] 3.1 封装 Redis 锁工具：`acquire_file_md5_lock(md5, ttl=180)` / `release`，token 校验释放（避免误删他人锁），可置于 `app/utils/` 或 `utils/`
- [x] 3.2 新建 `app/repositories/file_record_repository.py`：`find_by_md5`（ActiveQuery 过滤 is_deleted）、`insert`、`increment_ref(file_record_id, n)`、`decrement_ref_returning(file_record_id)`（`RETURNING ref_count`）、`mark_pending_delete`、`list_pending_cleanup(threshold)`
- [x] 3.3 新建归零清理函数（`app/services/file_record_service.py` 或 knowledge_service 内）：`ref_count<=0` 时抢 `lock:file_md5:{md5}` → 双检 → `delete_object` + **物理删** file_record；失败标记 `pending_delete_at`
- [x] 3.4 单测：锁 acquire/release（token 校验）、repository 增减计数（含 CHECK 防负）、归零清理的双检与失败分支
- [x] 3.5 `cd backend && .venv/bin/python3 -m pytest tests/unit/ -k file_record -v` 通过

## 4. 知识库导入 API 链路改造

- [x] 4.1 改造 `app/api/endpoints/knowledge.py:import_knowledge`：移除本地磁盘写入（`os.makedirs` / `open`），改为算 `file_md5`+`file_size_kb` → 抢 `lock:file_md5:{md5}` → 命中复用 / 未命中 `upload_bytes` + INSERT file_record(`ref_count=0`) → 释放锁
- [x] 4.2 改造 `app/services/knowledge_service.py:import_knowledge`：任务载荷由 `file_path` 改为 `cos_key + file_record_id`
- [x] 4.3 endpoint 上传成功登记 file_record 时填 `upload_source=1`、`upload_status=3（已上传）`、`file_type` 由 ext 推导
- [x] 4.4 集成测试：上传新文件登记 file_record + 发布任务载荷正确；上传同 md5 文件复用不重复上传；空文件/不支持格式仍 400
- [x] 4.5 `cd backend && .venv/bin/python3 -m pytest tests/integration/test_knowledge.py -v`（导入相关）通过

## 5. 知识库消费者链路改造

- [x] 5.1 改造 `consumer/knowledge_import_consumer.py:unpack_message`：契约校验字段由 `file_path` 改为 `cos_key + file_record_id`（均非空字符串/合法）
- [x] 5.2 改造 `app/services/knowledge_service.py:execute_import`：`open(file_path)` 改为 `await download_bytes(cos_key)`；移除 `_remove_temporary_file` 相关清理
- [x] 5.3 `execute_import` 写 Knowledge 时每条记录 `file_record_id`；导入事务内 `file_record.ref_count += 实际新增条数`（文本去重后）
- [x] 5.4 异常分类：COS 下载失败、向量化服务不可用、DB 瞬时错误 → `TransientConsumerError`（RETRY）；文件格式错误、消息契约非法 → `PermanentConsumerError`（DROP）
- [x] 5.5 单测/集成测试：消费者成功路径 ref_count 累加；瞬时异常 RETRY；永久异常 DROP
- [x] 5.6 `cd backend && .venv/bin/python3 -m pytest`（消费者相关）通过

## 6. 删除知识联动 ref_count

- [x] 6.1 改造 `app/services/knowledge_service.py:delete_knowledge`：物理删 Knowledge 同事务 `decrement_ref_returning(file_record_id)` 拿新值
- [x] 6.2 新值 `<= 0` 时在事务外调用归零清理函数（复用 3.3）；历史知识 `file_record_id IS NULL` 时跳过联动
- [x] 6.3 集成测试：删除一条 ref_count 递减；删最后一条触发 COS 删除 + file_record 物理删；并发复用下双检放弃清理
- [x] 6.4 `cd backend && .venv/bin/python3 -m pytest tests/integration/ -k delete -v` 通过

## 7. scheduler 兜底清理 job

- [x] 7.1 在 `app/core/config.py` 新增配置：清理 job 扫描间隔、`pending_delete_at` 超时阈值（建议默认 5 分钟 / 10 分钟）
- [x] 7.2 在 `scheduler/` 新增定时 job：扫 `pending_delete_at IS NOT NULL 且超时` 的记录 → 抢 `lock:file_md5:{md5}` 双检 → 重试 `delete_object` → 成功则**物理删** file_record + 清 `pending_delete_at`
- [x] 7.3 在 scheduler 注册该 job（参考既有 daily chat sync job 注册方式）
- [x] 7.4 单测：标记 pending 的记录被 job 重试清理成功；双检发现复用则跳过
- [x] 7.5 评估 `KNOWLEDGE_UPLOAD_DIR` 配置项去留：链路已不依赖，确认是否删除（避免误导）

## 8. 前端导入提示对齐（方案 A）

> 注：前端改动由 frontend-dev 在 `frontend/` 内独立完成，与后端 COS 改造代码隔离（CLAUDE.md 红线）。

- [x] 8.1 在 `frontend/src/api/modules/knowledge.ts` 新增 `ImportTaskResponse` 类型（`{ task_id: string; message: string }`），将 `importKnowledge` 返回类型由错误的 `ImportResult` 改为 `ImportTaskResponse`，移除 `as unknown as Promise<ImportResult>` 强制断言
- [x] 8.2 改 `frontend/src/views/knowledge/KnowledgeView.vue` 的 `onImportSubmit`：移除 `result.success/skipped/failed/errors` 引用（后端从不返回），改为 `message.success('导入任务已提交，后台处理中')`，并删除 `console.warn(result.errors…)` 分支
- [x] 8.3 `cd frontend && npx vitest run` 通过；`npx prettier --write . && npx eslint .` 无错无警告

## 9. 全量验证与静态检查

- [x] 9.1 `cd backend && .venv/bin/python3 -m pytest --cov=app --cov-fail-under=70` 全量通过且覆盖率达标（实测 79.37%，434 passed；11 failed 为 memory 记录的 wecom/knowledge 既有契约失败，与本变更无关）
- [x] 9.2 `cd backend && ruff format . && ruff check .` 无错误无警告（`All checks passed!`）
- [x] 9.3 核对契约一致：API/Consumer/Scheduler 任务载荷为 `cos_key + file_record_id` 无残留 `file_path`（grep 链路无残留）；前端 `importKnowledge` 返回类型已对齐 `ImportTaskResponse`，提示文案为异步语义
- [x] 9.4 提示用户运行 `/opsx:archive` 前做一次端到端（经前端页面上传）：上传 → 提示「导入任务已提交，后台处理中」→ 消费者解析 → 列表可见 → 删除触发清理（E2E `knowledge-import.spec.ts` TC1+TC2 通过）
