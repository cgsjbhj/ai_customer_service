## 1. 后端 Agent 层（schemas + prompts）

- [x] 1.1 `backend/app/agents/chat_analysis_report/schemas.py`：删除 SentimentItem / SentimentSummary / SentimentAnalysisResult / RiskEvent / RiskAnalysisResult / CustomerSegment / CustomerSegmentationResult；CustomerViewBatchResult 仅保留 demand，IssueViewBatchResult 仅保留 service_quality + product_issues
- [x] 1.2 `backend/app/agents/chat_analysis_report/prompts.py`：删除 SENTIMENT_PROMPT / RISK_PROMPT / SEGMENTATION_PROMPT；CUSTOMER_VIEW_BATCH_PROMPT 仅输出 demand，ISSUE_VIEW_BATCH_PROMPT 仅输出 service_quality + product_issues

## 2. 后端 Service 层

- [x] 2.1 `backend/app/services/chat_analysis_report.py` 批量分析编排：批 A reduce 仅产出诉求，批 B reduce 仅产出服务效果 + 产品问题；删除情绪/风险/分层的过滤、合并与降级分支
- [x] 2.2 报告生成主流程：删除 sentiment_result / risk_result / segmentation_result 的构建与写入（三列对新报告保持 NULL），返回维度元组收窄
- [x] 2.3 Markdown 生成：删除「四、客户情绪分析」「七、社群风险」「八、客户分层画像」章节，剩余章节连续重编号；_build_markdown 签名同步收窄
- [x] 2.4 `backend/app/models/chat_analysis_report.py`：三个 JSON 列字段保留，注释标记「已停用（2026-08），列保留历史数据」；确认无 alembic autogenerate 误判

## 3. 后端 API 层

- [x] 3.1 `backend/app/api/endpoints/chat_analysis_report.py`：删除 /chat-analysis/sentiment、/chat-analysis/risk、/chat-analysis/segmentation 三个端点
- [x] 3.2 module-status 端点与对应响应 schema：移除 sentiment / risk / segmentation 三个信号字段

## 4. 前端

- [x] 4.1 `frontend/src/api/modules/chat-analysis-report.ts`：删除 getSentiment / getRisk / getSegmentation 函数、Sentiment* / Risk* / CustomerSegment* / SegmentationData 类型，ModuleStatusData 移除三字段
- [x] 4.2 `frontend/src/views/chat-analysis/ChatAnalysisView.vue`：ModuleKey / MODULE_KEYS / loaded / loading / loaders 中移除 sentiment / risk / segmentation；删除三个折叠板块模板与状态引用、riskKindLabels；剩余板块编号连续调整

## 5. 测试

- [ ] 5.1 `backend/tests/unit/test_chat_analysis_report_service.py`：删除/调整三个维度相关断言，补充「新报告三列为 NULL」「Markdown 无三章节且编号连续」断言
- [ ] 5.2 `backend/tests/integration/test_chat_analysis_report_api.py`：删除三端点用例，调整 module-status 用例（响应不含三字段）
- [ ] 5.3 前端测试同步调整，运行 `cd backend && .venv/bin/python3 -m pytest` 与 `cd frontend && npx vitest run` 全部通过
