# Design

## Context

白名单现状：预置词库（`PRESET_WHITELIST_WORDS` 硬编码）+ 自定义词条存 `system_configs.reply_timeout.whitelist`（`[{word, mode}]`），控制中心抽屉可维护，消费侧 `is_whitelisted` 每事件现读。超时记录页已有事件列表（`TimeoutRecordsView`），事件含 `excerpt`（首条客户消息内容摘要，≤60 字截断）。

## Goals / Non-Goals

**Goals**：记录页勾选 → 首条消息内容沉淀为完全匹配词条；词库全量视图（预置+自定义+删除自定义）。

**Non-Goals**：不改回合状态机与扫描判定；不做模糊/正则匹配；不做按群维度过滤（词库全局生效）。

## Decisions

### D1. 词条 = 事件首条客户消息原文，完全匹配模式

入池词条取事件 `excerpt`（回合首条消息内容或 `[msgtype]` 兜底），以 `mode=exact` 写入。**为何不用包含匹配**：短词（"是"）用包含会误伤（"是否"“是的没错”等正常诉求被过滤）；完全匹配精确拦截逐字相同的噪音。
**已知边界**：超长消息在回合摘要处被截断（60 字），截断词与原文不等 → 完全匹配不命中，此类长消息本就不是本功能目标（噪音是短词）；词库可手动补录兜底。

### D2. 入池接口挂在 reply_timeout_events 路由，落点复用白名单存储

`POST /reply_timeout_events/filter_word`（body: `{word}`）→ `SystemConfigService.append_filter_word(word, updated_by)`：strip、非空、非 `[xxx]` 兜底格式校验、去重（对 custom 全量 + 预置词库判重）后 append `{word, mode: "exact", source: "timeout_record"}`；`GET /reply_timeout_events/filter_words` 返回 `{preset: [...], custom: [...]}`；`DELETE /reply_timeout_events/filter_word`（body: `{word}`）仅允许删自定义词条。
**理由**：入口在记录页，路由就近；存储与控制中心白名单同池，消费侧零改动（每轮现读已热生效）；`source` 字段可选标记来源（旧数据缺省视为控制中心录入）。
**替代方案**：复用控制中心 `save_timeout_rules` 全量保存——被否：前端需先读全量再合并，并发丢更新风险，且勾选场景应是最小变更。

### D3. 前端勾选即调接口，无确认弹窗

`TimeoutRecordsView` 表格加选择列，`on-checked` 直接调入池接口（n-data-table 的 row selection），成功后 toast + 行标记「已入池」；已存在 → warning toast；失败 → error toast。词库入口为页头按钮 → 抽屉/弹窗列全量词条（预置 tag 只读 + 自定义带删除）。
**为何无二级确认**：用户明确要求；操作可逆（词库可删），误勾成本低。

## Risks / Trade-offs

- [excerpt 截断边界] → D1 已述，长消息入池词不生效时词库可见词条长度，用户可自查；不做原文反查（需回读消息主数据，成本不成比例）。
- [并发入池竞态] → 追加为读改写 JSON，两个管理员同时勾选可能互相覆盖；记录页为管理员低频操作，接受（控制中心白名单编辑同现状）。
- [词条污染] → 词库全量可见可删，且 exact 模式误伤面小。

## Migration Plan

后端先发（新端点独立，无破坏），前端后发；旧白名单数据无迁移（`source` 缺省兼容）。回滚 = 前端回退（入口消失）+ 端点保留无害。

## Open Questions

（无）
