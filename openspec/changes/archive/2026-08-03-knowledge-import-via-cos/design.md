## Context

知识库导入链路当前依赖 API Pod 本地磁盘（`KNOWLEDGE_UPLOAD_DIR`）中转文件：API 写文件 → Redis Stream 传 `file_path` → Consumer `open(file_path)` 解析。但 `deployment-backend-api` 与 `deployment-backend-consumer` **均无 volume / PVC**，两 Pod 不共享存储，生产环境消费者读不到文件，链路实际不可用。

项目已有 `utils/cos_uploader.py`（`add-cos-file-uploader` 归档 change 引入）封装了 COS 简单上传，配置项 `COS_SECRET_ID/KEY/REGION/BUCKET` 与 `qcloud_cos` 依赖均已就绪，但尚未接入任何业务链路，且**缺少 download / delete 能力**。

本次：（1）补齐 COS download/delete；（2）把知识库导入链路从本地磁盘切到 COS；（3）借机引入 `file_records` 文件资产表，提供 `file_md5` 内容寻址去重、`ref_count` 活跃引用计数、归零清理与源文件溯源。

约束（来自 `backend/CLAUDE.md`）：
- 全异步架构，COS SDK 同步，必须 `asyncio.to_thread` 包装
- 所有模型逻辑删除（`is_deleted`），CURD 经 `ActiveQuery` 过滤
- 配置走 `Settings`，密钥不硬编码
- 业务层禁止抛 `HTTPException`，统一 `AppException`
- 新模型必须在 `models/__init__.py` 导入，否则 Alembic autogenerate 漏表

## Goals / Non-Goals

**Goals:**
- API 与 Consumer 通过 COS 跨 Pod 传递文件，链路在生产可用
- `file_records` 提供文件级资产台账：md5 去重、引用计数、溯源、归零清理
- 删除知识时联动释放底层 COS 存储（ref_count 归零即删）
- 复用既有 COS 上传工具与 Redis，不新增基础设施

**Non-Goals:**
- 不做 COS 分片上传 / 断点续传（简单上传 `put_object` 足够 ≤10MB 场景；`upload_status` 三态字段为未来分片上传预留，本次只产生「已上传」）
- 不做预签名 URL、COS 生命周期规则、跨业务模块文件共享治理
- 不做 ref_count 归零的延迟/批量清理优化（本次同步清理 + scheduler 兜底即足够）

## Decisions

### 1. 用 COS 作跨 Pod 文件媒介，而非共享 PVC

API 与 Consumer 不共享磁盘。选择 COS 而非给两个 deployment 挂共享持久卷（NFS/EFS）：
- 项目已有 COS 上传工具与配置，COS 是既定方向，挂 PVC 是第二套存储
- COS 额外带来内容寻址去重、CDN、生命周期管理能力，PVC 无此能力
- PVC 把存储后端锁死在特定 K8s 存储类，运维成本更高

**Alternatives**：共享 PVC——被否，理由如上。

### 2. 内容寻址去重：以 `file_md5` 为复用键

同一份文件（同 md5）在 COS 只存一份对象，重复上传时复用 `file_key`。这天然分对两种场景：
- 同名不同内容 → md5 不同 → 两条独立 file_record（同名但不同 id）
- 不同名同内容 → md5 相同 → 复用，`ref_count` 语义下不直接 +1（见 Decision 3）

`file_records.file_name` 在复用时**保留首次上传名**（稳定可预期；内容相同时取哪个名字不影响解析结果）。

**Alternatives**：不去重——浪费存储，违背资产台账初衷。

### 3. `ref_count` 语义：活跃引用数（条目级）

`ref_count` = 该 file_record 当前关联的、**存在**（未删除）的 Knowledge 行数。
- `+N`：消费者解析、文本去重后，实际**新增**的 Knowledge 条数（同事务）
- `-1`：删除一条 Knowledge（同事务）

故同一文件二次上传若内容已被文本级 `content_md5` 去重 skip，则实际新增 0 条，`ref_count` 不变——这是「文件级去重 + 文本级去重」叠加的正确结果。

**Alternatives**：方案 A（批次级「上传次数」计数）——被否。在不撤销整批导入、不做 GC 的前提下，方案 A 的 ref_count 只增不减，无生命周期价值。活跃引用数才能驱动归零清理。

### 4. 去重并发：Redis 锁 `lock:file_md5:{md5}` TTL 180s，不加唯一索引

按用户决策，**不加 `file_md5` 唯一索引**，改用 Redis 分布式锁串行化同 md5 的并发上传：

```
SET lock:file_md5:{md5} <token> NX EX 180
  → SELECT file_records WHERE file_md5=? (经 ActiveQuery 过滤 is_deleted)
     命中 → 复用 file_key + file_record_id（不动 ref_count）
     未命中 → upload_bytes(COS) → INSERT file_record(ref_count=0, status=已上传)
  → DEL lock (校验 token)
```

TTL 180s：简单上传 ≤10MB 文件正常数秒完成，180s 是进程崩溃后的兜底自动释放窗口。

**职责边界（关键）**：Redis 锁**只**覆盖「查 + 传 + 插」这一小段；`ref_count` 的日常 +N/-1 **不持锁**，靠 DB 原子 UPDATE + 行锁。归零清理的「删 COS」决策点复用同一把 md5 锁（见 Decision 6）。

**Alternatives（曾推荐被否）**：`file_md5` 唯一索引 + `INSERT ... ON CONFLICT DO UPDATE`——一行 UPSERT 把并发外包给 DB，代码更轻、更可靠。用户选 Redis 锁，trade-off 是需自行处理抢锁/超时/释放竞态，代码量更大。后续若锁维护成本过高可回退到此方案。

### 5. `ref_count` 维护全部进 DB 事务，用 `RETURNING` 取新值

- 导入：`INSERT N 条 Knowledge` 与 `UPDATE file_record SET ref_count = ref_count + N` 在**同一消费者事务** commit
- 删除：`DELETE FROM knowledges WHERE id=?` 与 `UPDATE file_records SET ref_count = ref_count - 1 RETURNING ref_count` 在**同一事务**
- 行锁保证并发增减不丢更新；`RETURNING` 拿到 -1 后的新值用于判断是否归零

### 6. 归零清理：物理删 COS 对象 + 物理删 file_record 行，锁内双检

```
删知识事务 commit 后（事务外）:
  new_ref = (上面 RETURNING 的值)
  if new_ref <= 0:
      抢 lock:file_md5:{md5}
        → 再次 SELECT ref_count 双检   ← 防止间隙期有人复用 +N
        → 仍 <= 0:
             delete_object(COS)  (asyncio.to_thread)
             DELETE FROM file_records WHERE id=?
        → 否则放弃（别人刚加了引用）
      释放锁
```

**双检（double-checked deletion）**是防误删的关键：无锁快路径看到 `<=0` → 抢锁后再确认 → 才真删。物理删 COS 对象释放存储；**物理删 file_record 行**（用户决策，破例不遵循 `backend/CLAUDE.md`「所有模型必须逻辑删除」红线——文件资产归零即彻底清理，不保留审计痕迹；`is_deleted` 字段因继承 Base 仍存在但恒为 0、不参与判定）。将来同 md5 再上传时 `find_by_md5` 查不到已删记录，正常新建。

COS 删除在 DB 事务**外**执行（`asyncio.to_thread`），避免长事务占连接、违反「事务内不做网络 IO」。

`CHECK (ref_count >= 0)` 约束保留作防御：正常不会 -1，出现则抛错回滚暴露 bug。

### 7. COS 删除失败 → scheduler 兜底重试

`delete_object` 是网络操作可能失败。失败时：
- `UPDATE file_record SET pending_delete_at = <now>`（加字段）
- 复用既有 `deployment-backend-scheduler` 进程，新增定时 job：扫 `pending_delete_at IS NOT NULL 且超时未清理` 的记录，抢 md5 锁 → 双检 → 重试删 COS → 成功则物理删 file_record + 清 `pending_delete_at`

不新建清理消费者，成本最低。job 的扫描间隔与超时阈值在实现时定默认值（如每 5 分钟扫、标记超过 10 分钟重试）。

### 8. 上传走模式 X（同步 `put_object`），`upload_status` 三态预留

API 请求内同步 `await upload_bytes`（内部 `to_thread`），成功才登记 file_record。`upload_status` 字段定义三态（未上传 / 上传中 / 已上传），但本次实现**只产生「已上传」**；未上传/上传中为未来分片上传（init→分片→complete）预留状态位。

### 9. `Knowledge` 新增 `file_record_id` 外键

每条 Knowledge 记录其源 file_record，支持「从知识反查源文件」，并作为 ref_count 统计与归零清理的反查依据（删知识时据此找到 file_record 做 -1）。

### 10. 下载方法返回 `bytes`，不落临时文件

`execute_import` 当前 `content = open(file_path).read()` 后传 `bytes` 给 strategy（txt/csv/xlsx 的 `load_and_split(content: bytes, ...)` 均吃 bytes）。故 `download_bytes(key) -> bytes` 零摩擦接入，无需把文件落地消费者本地临时盘，`_remove_temporary_file` 相应移除。

## Risks / Trade-offs

| 风险 | 缓解 |
|------|------|
| 引用计数 GC 误删（归零删除与并发复用竞态） | 锁内双检：抢 `lock:file_md5:{md5}` 后再次 SELECT 确认 ref_count 仍 `<=0` |
| Redis 锁持有者崩溃 | TTL 180s 自动释放；简单上传场景 180s 足够 |
| Redis 锁方案比唯一索引更重、更易出竞态 | 锁代码集中封装、含 token 校验释放；如维护成本过高可回退唯一索引方案（Decision 4 备选） |
| COS `delete_object` 失败留孤儿对象 | 标记 `pending_delete_at`，scheduler job 兜底重试 |
| ref_count 计数漂移 | 增减全部进 DB 事务 + `CHECK (ref_count >= 0)`；行锁保证不丢更新 |
| 两层 md5 混淆（文件级 vs 文本级） | spec 与代码注释明确：`file_records.file_md5`（文件级，复用 COS 对象）vs `knowledges.content_md5`（文本段级，Knowledge 去重） |
| Stream 任务载荷契约 BREAKING | `file_path` → `cos_key + file_record_id`，API/Consumer/Scheduler 须同步发布；详见 Migration |
| `KNOWLEDGE_UPLOAD_DIR` 残留误导 | 链路不再依赖；配置项是否物理删除留实现阶段评估 |

## Migration Plan

1. **DB 迁移先行**（Alembic，可逆）：
   - 建表 `file_records`（含 `CHECK (ref_count >= 0)`）
   - `knowledges` 加 `file_record_id` 列 + 外键 + 索引（nullable，历史行置 NULL）
2. **代码发布**（顺序）：
   - `cos_uploader` 加 `download_bytes` / `delete_object`（向后兼容，不影响既有上传）
   - `FileRecord` 模型 + repository/service
   - 知识库 API 上传链路 + 消费者下载链路 + 删除联动（三处同 PR，因 Stream 契约一致）
   - scheduler 清理 job
3. **部署**：API + Consumer + Scheduler **同步更新**（Stream 契约变更，新旧版本不兼容）
4. **回滚**：Alembic downgrade（先 drop `knowledges.file_record_id`，再 drop `file_records`）；代码回滚到上一版本。COS 上已上传对象回滚后成孤儿，可由人工或后续清理脚本处理（本次不自动）。

## Open Questions

- scheduler 清理 job 的扫描间隔与 `pending_delete_at` 超时阈值——实现时定默认值（初步建议：每 5 分钟扫、标记超 10 分钟重试）
- `KNOWLEDGE_UPLOAD_DIR` 配置项：链路不再使用，是删除还是保留——实现阶段确认
