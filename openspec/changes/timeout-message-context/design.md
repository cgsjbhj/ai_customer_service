# Design

## Context

摘要在消费侧生成：`excerpt = content or f"[{msgtype}]"`，采集侧对非文本消息已把 content 规范化为占位文本（实测 image → `【图片】`）。回合 Lua 的 customer 分支：无回合 → HSET 全字段 + ZADD（score=first_at）；有回合 → 直接 return 0（归入），摘要冻结。聊天记录页 `chat-records` 已有（`ChatRecordView.vue`），当前无 query 参数初始化。

## Goals / Non-Goals

**Goals**：回合摘要=回合内首条文本客户消息（占位单向补位）；记录页事件可跳转聊天记录并定位。

**Non-Goals**：不做图片 OCR/缩略图入推送；不改首条消息时间、阈值判定、once 语义；不回填历史事件摘要。

## Decisions

### D1. 占位补位在 turn Lua 的「归入」路径内原子完成

Python 侧判定并传参，Lua 不做字符串模式匹配：
- `reply_timeout_state.py` 新增占位判定纯函数 `is_placeholder_excerpt(content, msgtype)`：`content` 为空，或等于规范化占位（`【图片】/【语音】/【视频】/【文件】/【位置】/【链接】/【表情】` 等集合），或形如 `【{msgtype}】`/`[{msgtype}]` → True。
- `on_customer_message` 增参 `is_placeholder`（本条消息摘要是否占位）；Lua customer 分支：`EXISTS` 时，若 `HGET excerpt` 为占位标记且新消息非占位（ARGV 传入两个 0/1 标志 + 候选摘要）→ `HSET excerpt` 候选值后 return 0；否则维持 return 0。**占位判定结果以参数传入而非 Lua 内匹配**，脚本保持简单且可测。
- **为何单向且仅补摘要**：ZADD score（=首条时间）与 first_at 字段不动，扫描取回合窗口不受影响；文本摘要一旦存在不再覆盖，避免长对话反复改摘要。
- 幂等：重投同一文本消息 → excerpt 已是文本 → 不再写，行为一致。

### D2. 跳转链接由记录页前端拼装，聊天记录页补 query 初始化

记录页事件行加「查看消息」按钮 → `router.push({ name: 'chat-records', query: { roomid, date: first_at(CST) 的 YYYY-MM-DD, t: first_at } })`。`ChatRecordView` 补：mounted 时读取 query.roomid/date 初始化筛选，`t` 存在时滚动到首条 `msgtime >= t` 的消息（无则滚到底部）。
**理由**：记录页已有 roomid/first_at 全量数据，无需新后端接口；聊天记录页只需初始化与定位两个前端行为。

### D3. 补位不刷新 room_name

归入路径只补 excerpt；room_name 更新已有群名回流链路（rooms 主数据）负责，职责不混。

## Risks / Trade-offs

- [占位词集合不全（新 msgtype）] → `【{msgtype}】`/`[{msgtype}]` 形态兜底覆盖未知类型；集合可后续按需追加。
- [补位与闭合竞态] → 同一脚本内原子判定+HSET，Redis 单线程串行，无窗口。
- [聊天记录定位误差] → 按首条消息时间近似定位（±相邻消息），不追求精确锚点；找不到时落底。

## Migration Plan

Lua 与消费端同发（consumer 镜像）；既有开放回合摘要保持原值，自然衰减（TTL）；前端随后发布。回滚：镜像回退，Lua 旧版与旧调用参数兼容（新 ARGV 追加在尾部，旧脚本忽略即可——发布顺序上仍建议同发）。

## Open Questions

（无）
