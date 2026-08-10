# 设计：聊天分析报告增强

## Context

聊天分析报告（`ChatAnalysisReportService`）每日两时段跑 6 维 LLM 分析 + 配对落库 + Markdown 全文。现有「客户情绪分析」已支持群名/客户名展示（LLM 输出 roomid/customer_wx_user_id → 后端补名称），但诉求分类与产品问题表无来源信息；超时会话仅支持页面分页查看；绑定群配对只认单一负责人，值班群（多人共同值守）口径失真。

约束：
- 后端统一响应 `{code, msg, data}`，业务层禁止抛 HTTPException
- 不新增三方依赖（openpyxl 3.1 已在依赖中）
- 配置驱动沿用 `CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS` 模式（config.py 常量列表）
- 前后端隔离：后端改动不碰 frontend/，反之亦然；各自全量测试必须通过

## Goals / Non-Goals

**Goals:**
- 诉求分类 / 产品问题条目可溯源到群与客户，前端可跳转原始聊天
- 超时会话一键导出全量 Excel
- 值班群多负责人配对口径配置化，超时统计不失真
- 名称回填逻辑三维复用；配对口径构建收敛到 room_service

**Non-Goals:**
- 主题分布（topics）不加群名/客户名（跨群聚合，语义不通）
- 不改变员工时效归属口径（谁回复算谁的）
- 不改造历史报告数据（重跑报告才出新字段）
- 不引入 StreamingResponse 文件下载特例
- 企微推送 Markdown 的展示样式大改（仅同步加列）

## Decisions

### D1：条目来源用「证据反查」而非 LLM 摘取

`_analyze_demand` / `_analyze_product_issues` 在 `_filter_evidence` 之后，从 `groups` 构建 `msgid → (roomid, room_name, message)` 索引，取条目第一条 `sender_type=3` 证据消息得到 roomid 与 customer_wx_user_id。

- **为何不用情绪分析的 LLM 摘取模式**：transcript 消息头展示的是发送人昵称而非 userid，LLM 容易把昵称填进 customer_wx_user_id；证据 msgid 已经过真实性校验，反查 100% 准确且零 LLM 成本。
- **多条证据跨群时**：取第一条客户证据，与情绪表「单条消息」粒度保持一致的展示语义。

### D2：名称回填抽共用方法

`_analyze_sentiment` 现有的 RoomRepository + WecomExternalUserRepository 补齐逻辑抽为 `_backfill_source_names(items)`，三个维度复用。schema 侧 `DemandItem` / `ProductIssue` 新增 4 个 Optional 字段（`roomid`/`room_name`/`customer_wx_user_id`/`customer_name`），与 `SentimentItem` 对齐。

- 备选（各维度各写一份）：重复代码，违反用户「解除耦合」要求，否决。
- 注意：with_structured_output 会把新字段暴露给 LLM，回填时**无条件覆盖**，不信任 LLM 预填值。

### D3：导出走 base64 + 统一契约

`POST /chat-analysis/timeout-conversations/export` → `data: {filename, content_base64}`。

- **为何不用 StreamingResponse**：项目铁律统一 `{code, msg, data}`，且前端 axios 拦截器按 code 解包；单日单时段超时会话量级有限（百级），base64 体积代价可接受。
- Excel 生成封装为独立纯函数（输入事件列表 → 输出 bytes），service 只做查询 + 编排，格式化逻辑（时长/时间/分桶标签）与 `_build_markdown` 超时会话段共用标签常量。
- 导出查询复用 `repository.list_timeout_conversations`，传大 page_size 不如直接复用其不分页查询路径——实现时以不分页全量查询为准。

### D4：特殊分组口径收敛到 room_service

`room_service` 新增 `map_roomid_to_bound_responders(db, rooms) -> Dict[str, Set[str]]`：内部读 settings 特殊前缀与负责人列表，群名前缀命中 → 特殊集合 ∪ 已有绑定；否则 → 绑定单人群。`_build_events` 的 `bindings_map` 形参升级为 `Dict[str, Set[str]]`，`pairing.pair(bound_responder_user_ids=...)` 本就接受 set，零改动。

- **为何不放在报告 service**：报告 service 不感知特殊分组规则，后续口径调整只动 room_service + config。
- **为何并集而非覆盖**：已绑定负责人的特殊群不应丢原有口径。

## Risks / Trade-offs

- [新字段暴露给 LLM 可能预填垃圾值] → 回填时无条件覆盖
- [base64 增大响应体积 ~33%] → 数据量级小可接受；若未来量大再评估文件流特例
- [群名前缀误匹配（客户群名巧合含【央厨】）] → 采用带括号全前缀匹配，配置可回退
- [特殊负责人不是 staff 主数据成员，时效归属到「未匹配回复人」] → 与现有未匹配机制一致，运维补主数据即可
- [历史报告无新字段] → 前端 fallback `-`；文档提示需重跑报告

## Migration Plan

1. 后端上线（纯增量字段 + 新端点 + 新配置默认值），无需 DB 迁移
2. 前端上线（列 fallback 兼容旧报告）
3. 需要新列的历史日期用 `process_date(clear_existing=True)` 重跑
4. 回滚：直接回退代码即可，新字段为 Optional，旧代码读取兼容

## Open Questions

（无）
