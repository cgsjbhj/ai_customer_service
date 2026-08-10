# 聊天分析报告增强

## Why

管理层阅读聊天分析报告时遇到三个痛点：

1. **诉求/产品问题无法溯源**：诉求分类表与产品/活动问题表只有文字描述，不知道是哪个群、哪个客户提出的，无法跳转查证原始聊天，跟进改进时无从下手。
2. **超时会话无法导出**：超 15 分钟未回复会话只能在页面分页查看，运营需要导出 Excel 做线下复盘与追责。
3. **特殊分组配对口径错误**：群名带【央厨】【新架构】【轻巧】前缀的值班群没有固定负责人，由 5 位值班经理共同值守。当前绑定群只认单一负责人，导致这些群里其他值班经理的回复被误判为「未回复」，超时统计失真。

## What Changes

- **诉求分类 / 产品问题条目补充群名与客户名**：后端从条目已校验的 `evidence_message_ids` 反查证据消息，得到 roomid 与 customer_wx_user_id（不依赖 LLM 摘取，100% 准确），再经 RoomRepository / WecomExternalUserRepository 补齐名称；Markdown 报告与前端表格各加「客户」「群」列，前端附「查看聊天」跳转按钮。
- **超时会话 Excel 导出**：新增 `POST /chat-analysis/timeout-conversations/export`，用 openpyxl（已有依赖）生成 xlsx，base64 编码走统一 `{code, msg, data}` 响应；导出全部匹配行（不分页），支持 bucket_filter；前端超时会话卡片加「导出 Excel」按钮。
- **特殊分组多负责人配对口径**：config 新增特殊群组名前缀与共享负责人 userid 列表；群名命中前缀的群，配对时值班经理集合内任何人的回复都算有效回复（与已有绑定负责人取并集）；员工时效归属口径不变。
- **顺带重构**：情绪分析中的名称回填逻辑抽成共用方法，供情绪/诉求/产品三个维度复用；配对口径构建收敛到 room_service 单一函数，报告 service 不感知特殊分组规则细节。

## Capabilities

### New Capabilities

- `chat-analysis-item-attribution`: 诉求分类与产品/活动问题条目的群名/客户名归属（证据反查 + 名称补齐 + 报告/前端展示 + 聊天跳转）
- `timeout-conversation-excel-export`: 超 15 分钟未回复会话的 Excel 导出（全量、格式化列、统一响应契约）
- `special-group-responder-binding`: 特殊分组（值班群）多负责人配对口径（配置驱动、并集规则）

### Modified Capabilities

（无 — `openspec/specs/` 下无聊天分析报告相关主 spec，全部按新能力建档）

## Impact

- **后端代码**：
  - `app/agents/chat_analysis_report/schemas.py` — `DemandItem`、`ProductIssue` 增加 4 个 Optional 字段
  - `app/services/chat_analysis_report.py` — 共用回填方法、`_analyze_demand`/`_analyze_product_issues` 回填、Markdown 表加列、`_build_events` bindings_map 类型升级
  - `app/services/room_service.py` — 新增 `map_roomid_to_bound_responders`
  - `app/services/chat_analysis_export.py`（新）或 service 内方法 — Excel 生成
  - `app/api/endpoints/chat_analysis.py` — 新增导出端点
  - `app/core/config.py` — 两个特殊分组配置项
- **前端代码**：
  - `src/views/chat-analysis/ChatAnalysisView.vue` — 两表加列 + 跳转按钮 + 导出按钮
  - `src/api/modules/chat-analysis-report.ts` — 类型更新 + 导出 API 函数
- **API**：新增 `POST /chat-analysis/timeout-conversations/export`（非破坏）；demand / product-issues 响应新增字段（向后兼容，纯增量）
- **依赖**：无新增（openpyxl 已在 backend 依赖中）
- **兼容性**：历史报告 JSON 无新字段，前端 fallback 显示 `-`；需重跑报告才能看到群名/客户名
- **测试**：后端补 pytest 单测（回填、并集口径、导出可解析），前端更新类型并跑全量 vitest
