# 冒烟验证记录 — incremental-chat-sync-stream（任务 6.2）

日期：2026-10-15

## 已验证（本地完整半链路）

对本地 Redis db1（127.0.0.1:6379，与生产同版本语义）执行「发布 → 消费」半链路，一次性脚本（验证后已删除）：

| 步骤 | 操作 | 结果 |
|------|------|------|
| 1 | `XGROUP CREATE chat_incremental_stream gm-chat-incremental-workers 0 MKSTREAM` | ✅ 组创建成功 |
| 2 | `XADD chat_incremental_stream MAXLEN ~ 50000 * data=<契约载荷>` | ✅ 条目 `1792058596059-0` |
| 3 | `XREADGROUP GROUP gm-chat-incremental-workers smoke-local-once COUNT 1 STREAMS ... >` | ✅ 收到同一条目 |
| 4 | 载荷喂入真实 `ChatIncrementalConsumer.consume()`（unpack 契约校验 + 占位处理） | ✅ `ConsumerResult.SUCCESS` |
| 5 | `XACK` + `XDEL`（对齐 adapter 终态语义） | ✅ 清理完成 |

覆盖点：stream/group 命名、载荷契约（collect_date/roomid/room_name/messages/last_seq/published_at）、MAXLEN~50000 近似修剪、消费者组 at-least-once 读取、消费终态 XACK+XDEL。

## 未在本地验证（原因与安排）

1. **「采集 → 发布」半链路**：需企微会话存档 C-SDK（.so）与密钥，本机 Windows 无 SDK。由任务级单测（`test_incremental_chat_sync_task.py`，mock SDK 全链路）覆盖逻辑；真实执行在部署环境验证。
2. **生产 Redis 协议级冒烟**：用户已批准直连生产，但实测 10.200.180.12:6379 未对集群外暴露（同主机 PG NodePort 30432 可达，排除网络问题）；gmcs 集群亦不在本机 kubeconfig（仅 `guanmai-newprod` 主集群 context）。增量价值评估：新 stream 名仅本变更使用、无碰撞可能，Redis Streams 语义跨实例一致 → 不再绕道跳板执行。
3. **部署后验证清单**（design §8.3，发布时执行）：
   - 调度器日志「定时任务完成: id=incremental_chat_sync」周期 ≈ `CHAT_SYNC_INTERVAL_MINUTES`
   - 生产 db1 `chat_incremental_stream` 出现真实事件、consumer 日志出现「聊天增量事件已消费(占位)」
   - `collection_tracker`：当日 `partial`、昨日 `success`
   - **次日 03:00 聊天分析报告数据完整**（翻尾回归项）
   - Redis store 无 `daily_chat_sync` 残留定义（墓碑生效）
