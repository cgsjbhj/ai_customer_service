## 1. 数据模型与迁移

- [ ] 1.1 新增 `GroupDailyChatSummary` ORM 模型：唯一键 `(collect_date, roomid)`、逻辑删除、状态/指纹/重试/模型元数据及 `summary_json` 字段。
- [ ] 1.2 在 `app/models/__init__.py` 注册模型并新增 Alembic 迁移，创建唯一索引和查询索引。
- [ ] 1.3 实现摘要 repository：待处理记录查询、条件领取、成功/失败更新、日期和分页列表查询；复用 `ActiveQuery`。
- [ ] 1.4 为模型与 repository 补充单元测试，覆盖逻辑删除、幂等键与状态条件更新。

## 2. 摘要生成服务

- [ ] 2.1 定义 Pydantic 请求/响应与内部 LLM 输出 schema，包含五类运营信息、优先级/风险枚举及证据消息 ID。
- [ ] 2.2 新增版本化提示词与 `GroupDailyChatSummaryService`，复用 `get_llm()` 的异步调用能力。
- [ ] 2.3 实现消息规范化、稳定 source fingerprint、同指纹跳过、指纹变化置 stale、摘要状态流转和安全错误记录。
- [ ] 2.4 实现 token 预算下的按时间分段与汇总；保留图片占位符，不引入 OCR。
- [ ] 2.5 校验 LLM 结构化返回，并基于真实 `msgid` 重建证据；无效 ID 不得作为原文证据落库。
- [ ] 2.6 编写服务单元测试：短会话、空会话、长会话分段、JSON 校验失败、无效证据、重算、重试上限和单项失败。

## 3. 独立定时任务

- [ ] 3.1 新增 `scheduler/chat_summary/summary_task.py`，以应用级 async session 调用批处理服务；不得执行同步阻塞 I/O。
- [ ] 3.2 在 `scheduler/scheduler.py` 注册 `daily_chat_summary`，cron 固定为 `03:00`、时区 `Asia/Shanghai`，沿用 RedisStore、`coalesce=True` 与单实例约束。
- [ ] 3.3 实现最近 7 天补偿扫描、滞留 `generating` 回收、每项独立失败处理和批次级安全日志指标。
- [ ] 3.4 补充调度与批处理测试，验证 cron、仅处理采集完成记录、补偿、失败隔离和重复运行幂等。

## 4. 摘要查询 API

- [ ] 4.1 新增摘要 endpoint、service 查询方法和 schema：`POST /chat-summaries/dates`、`POST /chat-summaries/list`、`POST /chat-summaries/detail`。
- [ ] 4.2 将 router 聚合进现有 API 路由，使用全局认证与标准 `{code, msg, data}` 响应；业务层使用 `AppException` 表达不存在和未生成状态。
- [ ] 4.3 编写 API 集成测试：认证、参数错误、分页、成功列表、成功详情、未生成和不存在场景。

## 5. 前端展示与下钻

- [ ] 5.1 新增类型安全的 `group-daily-chat-summary` API 模块，统一使用共享 Axios 请求实例。
- [ ] 5.2 新增懒加载“群聊摘要”页面与会话挖掘导航入口，完成日期筛选、分页表格、空/加载/错误状态。
- [ ] 5.3 实现摘要详情抽屉或弹窗，展示概览、问题、客服处理、待跟进、风险和后端回查的原文证据。
- [ ] 5.4 扩展群聊记录页以读取 `collect_date`、`roomid` 路由 query，实现摘要页“查看原记录”自动定位和打开明细。
- [ ] 5.5 补充前端 API 单测及 Playwright 场景：筛选、详情、证据显示和原记录下钻。

## 6. 验证与交付

- [ ] 6.1 执行 `cd backend && .venv/bin/python -m pytest`；修复全部失败后记录结果。
- [ ] 6.2 执行 `cd frontend && npx vitest run`；修复全部失败后记录结果。
- [ ] 6.3 启动后端、前端和消费者，执行新增 Playwright E2E 场景并输出测试报告。
- [ ] 6.4 评审数据迁移、调度日志与敏感内容脱敏，确认无真实凭证或会话正文进入日志后归档变更。
