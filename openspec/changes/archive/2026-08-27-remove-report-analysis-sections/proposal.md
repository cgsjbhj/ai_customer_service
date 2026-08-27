## Why

聊天记录分析报告中的「客户情绪分析」「社群风险」「客户分层画像」三个板块业务价值低，但其 LLM 分析消耗了大量 token（情绪与分层占客户视角批次、风险占问题视角批次的提示词与分析输出），移除后可显著降低单次报告生成的 LLM 消耗并简化报告结构。

## What Changes

- **BREAKING** 移除三个报告板块的完整链路（LLM 分析 → API → 前端展示）：
  - 「客户情绪分析」（sentiment）：LLM 维度、`/chat-analysis/sentiment` 端点、前端折叠板块
  - 「社群风险」（risk）：LLM 维度、`/chat-analysis/risk` 端点、前端折叠板块
  - 「客户分层画像」（segmentation）：LLM 维度、`/chat-analysis/segmentation` 端点、前端折叠板块
- LLM 批量分析提示词同步裁剪：客户视角批（批 A）仅保留诉求分析；问题视角批（批 B）仅保留服务效果 + 产品/活动问题
- Markdown 报告移除「四、客户情绪分析」「七、社群风险」「八、客户分层画像」章节，后续章节重新编号
- `/chat-analysis/module-status` 响应移除 `sentiment` / `risk` / `segmentation` 三个字段
- **数据库列保留不删**（`sentiment_analysis_json` / `risk_analysis_json` / `customer_segmentation_json`），历史数据不动，仅代码层面不再读写；ORM 模型字段保留以避免 alembic 误判变更
- 同步清理相关单元测试与集成测试

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-report-progressive-loading`: module-status 信号与前端折叠模块清单移除 sentiment / risk / segmentation 三项，模块懒加载范围随之收窄

## Impact

- **后端**：
  - `backend/app/services/chat_analysis_report.py`：批 A/批 B 分析编排、Markdown 生成（章节删除与重编号）、字段读写
  - `backend/app/agents/chat_analysis_report/schemas.py`：删除 `SentimentItem` / `SentimentSummary` / `SentimentAnalysisResult` / `RiskEvent` / `RiskAnalysisResult` / `CustomerSegment` / `CustomerSegmentationResult` 及批次结果模型中的对应字段
  - `backend/app/agents/chat_analysis_report/prompts.py`：删除 SENTIMENT_PROMPT / RISK_PROMPT / SEGMENTATION_PROMPT，裁剪两个批量提示词
  - `backend/app/api/endpoints/chat_analysis_report.py`：删除 3 个端点，调整 module-status
  - `backend/app/models/chat_analysis_report.py`：保留列，仅更新注释说明已停用（列不删）
  - `backend/app/schemas/`（ModuleStatusResponse）：移除 3 个字段
- **前端**：
  - `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：删除 3 个折叠板块、模块键与加载函数
  - `frontend/src/api/modules/chat-analysis-report.ts`：删除 3 个接口函数与类型
- **测试**：`backend/tests/unit/test_chat_analysis_report_service.py`、`backend/tests/integration/test_chat_analysis_report_api.py` 同步调整
- **不受影响**：数据库 schema（无 alembic 迁移）、历史报告数据（列保留，历史 Markdown 报告原样保留）
