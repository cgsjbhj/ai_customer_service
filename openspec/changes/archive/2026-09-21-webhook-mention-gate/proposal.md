# 变更: 群聊 @机器人名门禁 (webhook mention gate)

## Why

2026-09-21 生产日志 (gm-backend-api-77f6996877-rvc47.log) 暴露: 群聊里一条未@机器人的普通文本 (团餐行业新闻分享, contentType=1) 通过全部准入过滤后被发布任务执行, 机器人在群里对新闻"接话"。根因是现有准入 (回声拒收/事件类型白名单/消息形态白名单) 均作用于"消息过滤"维度, 系统中不存在"触发条件"维度——`mention_strip` 只做@前缀剥离 (文本净化器), 从不判定"是否该响应"。当前真实语义是: 机器人所在群的每条 contentType=1 文本无论是否@都会唤醒, 造成打扰与无效 LLM 调用。

## What Changes

- 新增 `MentionGateStage` 责任链 stage: 群聊消息 (`isGroupChat=True`) 必须以 `@机器人名` 开头才放行发布任务, 否则短路拦截 (不调 LLM、不落库、不回发), HTTP 返回 200 空 pair (防有机云非 2xx 重推)。
- 单聊 (`isGroupChat=False`) 保持全响应, 不受门禁影响。
- 仅@机器人名无正文的消息维持现状拦截 (`mention_strip` 剥离后为空短路), 本变更不改变该契约。
- `MentionParser` 新增 `has_mention()` 判定方法, 门禁与剥离共用同一前缀构造 (`@{robot_name.strip()}`), 单一事实来源。
- `robot_name` 配置为空时门禁 fail-close: 群聊消息一律拦截 (宁可不响应, 不可乱响应)。
- 启动时校验 `WEBHOOK_ROBOT_CONFIG` 中各 robot 的 `robot_name` 非空, 缺失即启动失败——把配置错误从"运行时静默故障"提前到"部署时立刻暴露" (历史教训: 2026-09-15 前配置写「客服小助手」而实际机器人名「麦闪闪2」, 前缀匹配静默永假)。

## Capabilities

### New Capabilities

- `webhook-mention-gate`: 群聊@机器人名门禁——群聊消息仅以@机器人名开头才触发响应; 拦截日志契约; robot_name 缺失时 fail-close; 启动配置完整性校验。

### Modified Capabilities

- `robot-mention-parse`: 新增「@机器人名前缀判定」需求——暴露与剥离一致的前缀判定能力 (`has_mention`), 供门禁与剥离共用, 避免两处前缀构造漂移。既有剥离需求不变。

## Impact

- `backend/app/services/webhook_pipeline.py`: 新增 `MentionGateStage`, 插入责任链 `image_merge → mention_gate → mention_strip → injection_detect → publish` (必须在 `mention_strip` 之前, 因 strip 会剥掉@前缀销毁判定证据)。
- `backend/app/utils/mention_parser.py`: 新增 `has_mention()` 静态方法。
- `backend/app/core/config.py` 或 `backend/app/core/webhook_config.py`: 启动校验 robot_name 非空 (落点在 design 阶段定)。
- `backend/app/api/endpoints/conversations.py`: pipeline 组装处插入新 stage。
- `deploy/kubernetes/release/secret.yaml`: 生产 `WEBHOOK_ROBOT_CONFIG` 当前**不含 robot_name** (只有 agent_id/send_source/access_key/access_secret/api_base_url), 而生产环境变量覆盖 config.py 代码默认值——启动校验上线前必须先补齐 secret, 否则 api + consumer 双进程 import 即抛 ValueError 直接 CrashLoopBackOff (环境变量取值优先级: 真实环境变量 > .env > 代码默认, 见 config.py 注释)。
- 测试: `tests/integration/test_webhook_api.py` (门禁放行/拦截用例 + 既有 `test_payload_carries_sender_id_user_id` 适配)、`tests/unit/test_webhook_config.py` (既有空名 skip 用例反转为抛错断言)。
- 已知边界: 门禁位于 pipeline 内 `resolve_session` 之后, 未@群消息仍会创建 Redis 会话映射键 (600s TTL 自动过期, 无落库), 代价可忽略。
- 行为变更提示: 上线后群聊普通文本不再触发响应——这是本变更的目的; 若有机云@格式与前缀假设不符, 拦截 WARNING 日志 (含 content 前 50 字) 是唯一观察窗口。
