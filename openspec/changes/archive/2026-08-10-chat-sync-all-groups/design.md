## Context

见 proposal.md —— 当前 `daily_chat_sync`(scheduler/chat_sync)只采集"企微客户群且包含机器人 `maiyun`"的群消息:经 `get_group_detail`(`/cgi-bin/externalcontact/groupchat/get`)验证,90501 非客户群 / 49008 已解散 / 92002 跨企业返回 `False`,该群不进 `_known_roomids`,`_group_by_date` 随后把这些群的消息静默丢弃(仅 debug 日志)。

本次把拉取范围放开为"所有群聊",单聊仍排除,非客户群元数据降级。

## Goals / Non-Goals

**Goals:**
- 所有群聊(含非客户群、内部群、不含机器人的群)的 text/image 消息全部入库
- 非客户群群名/成员信息不可用时,消息照常落库并降级标记
- 不为已知失败的群重复调用失败 API
- 改动收敛在 `scheduler/chat_sync/fetcher.py` 与其单测,零 DB 迁移

**Non-Goals:**
- 单聊(1对1)消息:不引入(roomid 为空,`_format` 必填校验已排除)
- 消息类型扩展:保持 text/image
- 历史 backfill:已被跳过的历史消息不重放
- 下游行为调整:群日摘要、分析报告、rooms 表同步不改(见 Risks)

## Decisions

### D1: 消息放行不再依赖群验证结果

**决定**:`_group_by_date` 删除 `roomid not in self._known_roomids` 丢弃分支。消息只按 msgtype(text/image)、msgtime 目标日期过滤;`roomid` 非空即放行。

**理由**:当前 `_known_roomids` 是"验证通过才放行"的门槛,放开全量后它不再承担消息过滤职责,否则会把目标内的非客户群又筛掉。`_format` 已保证 `roomid` 必填,天然排除单聊。

**替代方案**:维护"验证失败群黑名单"反向过滤——增加状态集且与消息过滤耦合,不如直接移除过滤维度。

### D2: `_ensure_known_rooms` 语义重构为"尽力解析群元数据"

**决定**:收集本批所有 roomid → 对新 roomid 调 `get_group_detail`,无论成功/失败都缓存到 `_room_detail_cache`(dict 或 `False`)并把 roomid 计入 `_known_roomids`;成功时填充 `_room_name_map` 与成员。

**理由**:`get_group_detail` 返回值从"是否放行"变为"元数据来源"。`_room_detail_cache` 全量缓存(含 `False`)让 `_resolve_senders`/`sync_all_known_members` 能识别"已知非客户群",避免同批重复调用。

**替代方案**:单独维护 `_failed_roomids` 集合区分"验证失败"——语义更清晰,但多一套状态,缓存值已能表达(`False`),收益有限。

### D3: 失败群元数据降级路径

**决定**:
- `_group_by_date`:该群消息的 `room_name = self._room_name_map.get(roomid, "")`(缺失为空,已成立)
- `_resolve_senders`:当 roomid 缓存为 `False` 或抛异常时,该 room 未命中发送者全部按 `(uid, 4)` 兜底,不重复调 API
- `sync_all_known_members`:缓存为 `False` 的群直接 `continue`

**理由**:三条路径都依赖 `get_group_detail` 的 `member_list`,失败时无法补录,降级为 unknown 是唯一合理结果;显式跳过失败群消除无谓的限频空转(每失败群一次 0.3s 等待)。

### D4: 不改变持久化/读取/下游

**决定**:`persister.py`、`chat_record_days` 模型、读取端点、群日摘要、分析报告、rooms 同步均不改。非客户群消息按 (collect_date, roomid) 正常 upsert,`room_name` 为空。

**理由**:数据模型天然兼容(room_name 可空、messages_json 结构不变),下游消费方自会看到新增数据。改动收敛是本次首要约束。

### D5: `get_group_detail` 异常路径统一缓存为 `False`

**决定**:`_ensure_known_rooms` 对 `get_group_detail` 的所有非 dict 结果统一缓存进 `_room_detail_cache`:
- 返回 `False`(90501 非客户群 / 49008 已解散 / 92002 跨企业)→ 缓存 `False`
- **抛异常**(其他错误码、access_token 刷新失败、HTTP 异常)→ 捕获后同样缓存 `False`

**理由**:`get_group_detail` 存在三条返回路径,原设计只覆盖 dict 与 `False`,遗漏 `raise RuntimeError` 分支。若异常不缓存,roomid 已在 `_known_roomids`(D2 收集时全加)但 `_room_detail_cache` 缺键,`_resolve_senders` 会对未命中发送者的该群再次调 `get_group_detail`,违反 Goals #3"不为已知失败的群重复调用失败 API"。

**代价/边界**:网络抖动会把客户群当轮缓存为失败、元数据降级一轮;因每轮重建缓存,下一轮自愈,影响仅一轮。已确认接受。

**替代方案**:区分"确定性失败(90501 等→`False`)"与"瞬时失败(网络/5xx→可重试不缓存)"——语义更精确,但需维护第二套状态,收益有限。

### D6: 内部群 image 消息走完整 COS 上传链路(接受现状)

**决定**:不修改 image 链路(`_resolve_image_metas`/`sync_task.py`)。内部群、非客户群的 image 消息与客户群一致:下载 → 上传 COS → 登记 `file_record`。COS 存储/流量成本与隐私暴露面随内部群图片量线性上升,作为已知接受项记录。

**理由**:本次改动收敛于 `fetcher.py` 是首要约束(Non-Goals);在 image 链路按群类型过滤需改动 `sync_task.py` 并引入"该 roomid 是否客户群"判定,超出本 change 范围。

**替代方案**:按群详情缓存是否为 dict 过滤,非客户群图片只落元数据不上传 COS——可收敛成本与隐私面,但需单独变更,并需评估前端对"无 `image_url` 的图片消息"的展示降级。

### D7: 群验证为每轮全量重调,性能上限以群数 N 为准

**决定**:不引入群验证结果持久化。`daily_chat_sync` 每轮新建 `ChatFetcher` 实例(`sync_task.py`),`_known_roomids`/`_room_detail_cache` 每轮重建;本批消息出现的每个群每轮调一次 `get_group_detail`,0.3s 串行限频。每轮额外耗时 ≈ N×0.3s(N 为本轮活跃群数),作为已知上限接受。

**理由**:采集为后台定时任务,分钟级等待可接受;持久化验证结果(DB/Redis)引入缓存失效与一致性成本,收益仅在群数显著增大时才体现。

**替代方案**:将群验证结果按 roomid 持久化并带 TTL(如 24h),可将每轮耗时收敛到"仅新增群";群数过千时再评估。

## Risks / Trade-offs

- [首次/补拉会遇到大量此前被丢弃的群,逐一调 `get_group_detail` 受 0.3s 限频拖慢采集] → `_room_detail_cache` 同批去重;失败群仅调一次;`_known_roomids` 为会话内内存态,跨轮仍会重调,属可接受上限(企微群数量有限)
- [内部群/非客户群 image 消息随放开进入 COS 上传链路,存储/流量/隐私面上升] → 见 D6,本轮接受现状;如需收敛按 D6 替代方案单独变更
- [网络抖动导致客户群 `get_group_detail` 瞬时失败并缓存为 `False`] → 该群当轮 room_name 缺失、发送者降级为 4;每轮重建缓存,下一轮自愈,影响仅一轮(见 D5)
- [rooms 表 `sync_from_chat_records` 产生群名为空的行] → 已确认接受;前端 `RoomView`/聊天记录页已对空群名降级为 roomid
- [群日摘要会遍历到非客户群,LLM 成本与噪声上升] → 用户已确认"摘要先不管";如需约束,后续可在摘要侧按 `room_name` 非空过滤
- [企微存档范围若本就不含非客户群会话,放开后数据量不变] → 属数据源配置,无需代码处理;至少消除主动丢弃与"无法报错"问题
- [消息量上升导致单日入库数据增大] → `CollectionTracker` 按日标记不受影响;清洗 job(>30 天物理删)照常兜底

## Migration Plan

- 部署:纯采集链路代码变更,无数据库迁移、无 API 变更,随 `scheduler/chat_sync` 一并发布
- 生效:下一轮 `daily_chat_sync` 起,新出现的非客户群消息开始入库;历史已丢弃消息不回补
- 回滚:回退 `fetcher.py` 变更即恢复"仅客户群"行为,无数据污染(放开只增不减)
