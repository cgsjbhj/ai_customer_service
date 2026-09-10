# 聊天分析报告：LLM 并发从 15 降至 5

## Why

上一变更（`chat-analysis-concurrency-and-push-time`）已将报告生成 LLM 并发从 200 降至 15，
但生产环境在 15 并发下依旧出现 429 限流报错。当前模型服务方为 GLM 大模型，其限流阈值
低于 15 路并发所能承受的瞬时压力，需进一步降并发到 5 以适配 GLM 的使用配额，让重试
退避机制只在偶发抖动时兜底，而非常态性吸收限流。

## What Changes

- **LLM 并发上限 15 → 5**：`app/agents/chat_analysis_report/invoker.py` 模块常量
  `LLM_CONCURRENCY` 由 15 改为 5，`map_invoke` 信号量随之收紧；调用链路、重试与兜底
  逻辑不变，仅并发度变化。
- 同步修正常量旁注释（限流背景由 DeepSeek 表述改为 GLM）与单测断言
  （`test_chat_analysis_llm_invoker.py` 的 `LLM_CONCURRENCY == 15` 断言改为 5）。
- 无破坏性 API 变更：不涉及 HTTP 接口、数据库结构与消息契约。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `chat-analysis-llm-invoker`：Requirement「并发 map_reduce 分块调用」中并发上限由 15 改为
  5——信号量约束机制、失败块丢弃语义不变，仅数值变化。

## Impact

- **代码**：`backend/app/agents/chat_analysis_report/invoker.py`（`LLM_CONCURRENCY` 常量与注释）
- **测试**：`backend/tests/unit/test_chat_analysis_llm_invoker.py`（并发常量断言与用例名/注释）
- **运行时影响**：报告生成壁钟耗时进一步拉长（相对 15 并发约 3 倍，03:00 任务预计 07:30 前
  完成），09:30 分享推送仍有余量；GLM 侧瞬时并发压力与 429 重试概率显著下降。
- **不受影响**：报告内容与质量口径、重试/兜底链路、月报链式任务、分享链接推送时间、前端。
