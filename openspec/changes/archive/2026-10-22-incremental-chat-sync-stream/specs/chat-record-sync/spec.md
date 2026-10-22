# Spec Delta

## ADDED Requirements

### Requirement: 分钟级增量采集触发

聊天记录采集 SHALL 由 interval 触发器驱动，默认每 5 分钟执行一轮，间隔 SHALL 可经配置项调整（默认 5、下限 1 分钟）。每轮从上次游标（seq）增量拉取，采集范围、消息过滤、发送者标记、图片资产登记、按天+群持久化等语义与既有需求完全一致；本能力其他需求中所述采集链路（原文称 `daily_chat_sync`）自本需求生效起由 interval 采集任务承载。被停用的每日采集任务定义 SHALL 从调度器持久化存储中清除（墓碑机制），SHALL NOT 继续按旧 cron 触发。同轮次任务执行超过间隔时 SHALL 不并发执行（单实例互斥）。

#### Scenario: 按配置间隔触发

- **WHEN** 调度器以默认配置运行
- **THEN** 采集任务每 5 分钟触发一轮，每轮仅拉取上次游标之后的新消息

#### Scenario: 游标断点续拉不受频率影响

- **GIVEN** 上一轮采集推进游标至 seq=2000 后调度器重启
- **WHEN** 采集任务再次触发
- **THEN** 从 seq=2000 继续增量拉取，重启期间的消息不丢失、不重复入库

#### Scenario: 旧每日任务停用不重复触发

- **WHEN** 新 interval 采集任务注册、旧每日任务 id 进入墓碑清单后调度器启动
- **THEN** 调度器持久化存储中旧任务定义被清除，仅存在 interval 采集任务

#### Scenario: 单实例互斥

- **WHEN** 某轮采集执行耗时超过触发间隔
- **THEN** 下一轮触发不与执行中任务并发，待其完成后合并执行

### Requirement: 全量成员同步独立为每日任务

全量群成员同步 SHALL 从采集任务中移出，由独立的每日定时任务承载：以 `chat_record_days` 保留期内（近 30 天）出现过的群（distinct roomid，有消息即有行）为已知群集合，逐群刷新成员并按既有语义 upsert（含跳过群详情获取失败的群、限频节奏、`update_existing` 更新名称/类型）。分钟级采集轮 SHALL NOT 执行全量成员同步；批内发送者未命中时的按需整群补录行为保持不变。

#### Scenario: 采集轮不做全量成员同步

- **WHEN** 一轮 interval 采集完成消息持久化
- **THEN** 该轮不逐群调用群详情接口做全量成员刷新

#### Scenario: 每日任务全量刷新成员

- **WHEN** 每日成员同步任务触发
- **THEN** 对 `chat_record_days` 近 30 天出现过的全部群逐群刷新成员并写入 `wecom_external_users`，群详情获取失败的群被跳过且不中断任务

#### Scenario: 批内按需补录保持不变

- **WHEN** 采集轮某批出现 `wecom_external_users` 未命中的发送者
- **THEN** 仍按既有规则触发整群补录并回填 `sender_type`，补录失败归为 4（未知）

### Requirement: 群详情接口结果跨轮缓存

采集轮内对群详情接口（`get_group_detail`）的调用结果 SHALL 缓存于 Redis 并跨采集轮复用：成功结果（群详情 dict）与失败结果（False）均缓存，缓存键按 roomid 区分、带 TTL（默认 24 小时，可配置）。缓存命中时 SHALL NOT 重复调用企微接口；TTL 过期或缓存缺失时调用一次并回写缓存。缓存 SHALL NOT 改变发送者标记与降级规则的语义（缓存 False 与现场调用 False 的降级行为一致）。

#### Scenario: 缓存命中不调接口

- **GIVEN** 群 R 的详情结果已在缓存中（当日早间采集轮写入）
- **WHEN** 后续采集轮再次需要群 R 的详情
- **THEN** 直接使用缓存结果，不调用企微群详情接口

#### Scenario: 失败结果同样缓存且降级一致

- **GIVEN** 群 R 非客户群，群详情接口返回失败，结果 False 已入缓存
- **WHEN** 后续采集轮遇到群 R 的未命中发送者
- **THEN** 不再重复调用群详情接口，未命中发送者直接归为 4（未知），与现场调用失败的降级行为一致

#### Scenario: TTL 过期后重新获取

- **GIVEN** 群 R 的详情缓存已超过 TTL
- **WHEN** 采集轮再次需要群 R 的详情
- **THEN** 重新调用群详情接口并回写缓存

## MODIFIED Requirements

### Requirement: 采集进度 partial/success 状态机

`CollectionTracker.status` SHALL 支持 `partial`（当天仅采到部分）与 `success`（完整采完）两种取值。当天日期（`collect_date` == 当天）的消息持久化时 SHALL 标记为 `partial`；历史日期（`collect_date` 早于当天）SHALL 翻转为 `success`——由包含该日期消息的批次持久化触发，或由每轮采集收尾的「历史日期翻尾」步骤统一完成（将 `collect_date < 当天` 且 `status = partial` 的记录批量翻转为 `success`），二者满足其一即可；翻尾步骤保证静默日（跨日后不再有该日期新消息到达）也能翻转为 `success`，读取端按 `success` 过滤不受影响。补拉窗口/缺失日期判定机制已随「采集不做目标日期过滤」需求移除，本需求不再依赖。`mark_collected` 对已存在的 tracker 记录 SHALL 累加 `message_count`（累加本次净增消息数，非原始批大小）、`last_seq` 取较大值，而非覆盖，以支持同一天多轮采集。

#### Scenario: 启动当天采集成 partial

- **GIVEN** 2026-10-13 全天 interval 采集多轮执行，每轮均有当日新消息
- **WHEN** 当日任一轮持久化完成
- **THEN** `collection_tracker` 中 `collect_date=2026-10-13` 的记录 `status=partial`，`message_count` 为各轮净增累加值

#### Scenario: 次日重采翻转 success

- **GIVEN** `collect_date=2026-10-13` 记录 `status=partial`
- **WHEN** 2026-10-14 00:05 的采集批次含 2026-10-13 23:59 的消息并持久化
- **THEN** 该记录 `status` 翻转为 `success`（无需整日重采）

#### Scenario: partial 日期视为缺失纳入补拉

- **GIVEN** `collect_date=2026-10-13` 记录停留在 `status=partial`，且跨日后该日期再无新消息到达
- **WHEN** 补拉窗口机制已随「采集不做目标日期过滤」需求移除，不再有重采路径
- **THEN** 由每轮采集收尾的翻尾步骤将该记录翻转为 `success`（见下述场景），读取端按 `success` 过滤不受影响

#### Scenario: 静默日经翻尾步骤翻转 success

- **GIVEN** `collect_date=2026-10-13` 记录 `status=partial`，且 2026-10-14 凌晨无任何 2026-10-13 日期的新消息到达
- **WHEN** 2026-10-14 任一采集轮执行收尾翻尾步骤
- **THEN** `collect_date=2026-10-13` 记录 `status` 翻转为 `success`，无需重新拉取消息

#### Scenario: message_count 累加净增量、last_seq 取较大值

- **GIVEN** `collection_tracker` 已有 `(collect_date=2026-10-13, status=partial, message_count=30, last_seq=1500)` 的记录
- **WHEN** 同日期第二批消息（80 条，msgid 均不与已有重复，最大 seq=2000）采集完成并 `mark_collected`
- **THEN** 记录更新为 `message_count=110`（累加净增量 80）、`last_seq=2000`（取较大值）
