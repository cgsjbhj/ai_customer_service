# Design: 群聊 @机器人名门禁

## Context

见 proposal.md (Why)。现状约束:

- webhook 责任链现有序列: `image_merge → mention_strip → injection_detect → publish` (`app/services/webhook_pipeline.py`), stage 返回非 `CONTINUE` 即整体短路。
- `MentionParser.parse` (`app/utils/mention_parser.py`) 已实现前缀匹配与剥离, 前缀构造为 `@{robot_name.strip()}`。
- `WebhookConfig` (`app/core/webhook_config.py`) 模块级实例化 (`webhook_config = WebhookConfig()`), `__init__` 已有 fail-fast 校验先例 (`_validate_robot_names` 互为前缀检测), import 即执行——Web API 进程与消费者进程均覆盖。
- 入口 `_send_message_webhook` (`app/api/endpoints/conversations.py`) 的既有准入 (回声/事件类型/消息形态) 均在 `resolve_session` 之前; 责任链在其后执行。

## Goals / Non-Goals

**Goals:**

- 群聊消息仅以@机器人名开头才放行发布任务, 拦截路径零副作用 (不调 LLM/不落库/不回发)。
- 判定与剥离共用同一前缀规则, 单一事实来源。
- 配置错误 (robot_name 空) 在部署时暴露, 而非运行时静默。

**Non-Goals:**

- 不改变单聊全响应行为; 不改变剥离契约与剥空短路现状。
- 不实现@后无内容的欢迎语回复 (已否决, 维持拦截)。
- 不恢复图片链路 (`message.image` 仍在事件类型白名单外); 不在有机云平台侧配置过滤。

## Decisions

### D1: 门禁实现为责任链 stage, 置于 `mention_strip` 之前

新增 `MentionGateStage` (`name="mention_gate"`), 序列变为 `image_merge → mention_gate → mention_strip → injection_detect → publish`。

- **必须在 `mention_strip` 之前**: strip 会剥掉@前缀, 置后则门禁永远无法区分"被@的"与"普通的"消息。
- **置于 `image_merge` 之后**: contentType=7 第一阶段在 `image_merge` 即短路, 门禁不会遇到图片占位消息; 若未来恢复图片链路, 群聊图片 (无@) 被门禁拦截属预期行为, 无需特判。
- 备选「入口准入」(在 `resolve robotKey` 后、`resolve_session` 前拦截): 可避免为未@消息创建 Redis 会话映射键, 但入口继续膨胀, 且 mention 判定与剥离分居两处。会话映射是 600s TTL 的 Redis 键、无落库, 代价可忽略, 故弃。

### D2: 前缀判定提取为 `MentionParser.has_mention()`

静态方法 `has_mention(content, robot_name, is_group_chat) -> bool`, 与 `parse` 共用同一前缀构造; `parse` 内部改用 `has_mention` 做前置判断 (剥离语义不变)。

- 备选「gate 内自行 startswith」: 前缀构造两处维护, 一旦漂移 (如空格处理、strip 差异) 判定与剥离互相矛盾——历史上 robot_name 错配已证明该配置路径脆弱, 不再增加独立实现。

### D3: robot_name 为空时 fail-close (群聊一律拦截)

群聊 + 未判定到@前缀 (含 robot_name 为空) → `SHORT_CIRCUIT`。单聊不受影响。

- 备选 fail-open (空名放行): 门禁静默失效, 群聊回到全响应现状, 违背本变更目的, 弃。
- **可达性说明**: 生产 secret 的 `WEBHOOK_ROBOT_CONFIG` 补齐 robot_name 之前 (见 Migration Plan), 该分支是活代码——当前 repo secret.yaml 无 robot_name, 线上按取值优先级极可能 robot_name 为空, 即 @剥离在生产从未生效; secret 补齐后该分支退化为防御纵深 (正常装配下不可达, 仅单测经注入触达)。

### D4: 启动校验扩展 `WebhookConfig._validate_robot_names`

在既有互为前缀校验中增加非空校验: 任一 robot 的 `robot_name` 缺失/空白即抛 `ValueError`, 错误信息指明 robotKey。沿用模块级实例化的 import 即校验, 无需新增启动钩子; 方法语义从"互为前缀校验"扩展为"robot_name 完整性校验" (重命名 `_validate_robot_names` → `_validate_robot_name_rules` 以反映扩展后的职责)。

- **波及面 (经全仓 grep 核实)**: 直接 import `webhook_config` 模块的运行时仅两处——`app/api/endpoints/conversations.py` 与 `consumer/webhook_agent_consumer.py`, 对应 api 与 consumer 两个 deployment, 校验失败即双进程 CrashLoop (见 Migration Plan 部署顺序); `scripts/` 下离线脚本不 import 该模块, 不受影响; 其余引用均为测试。
- **已知边界**: `.env.example` 的 `WEBHOOK_ROBOT_CONFIG={}` 空配置可 vacuous 通过校验 (无 entry 可校验)——空配置会让全部 webhook 请求在 robotKey 解析处 400, 属既有行为, 校验不负责拦截, 声明即可。
- 备选「Settings 的 pydantic validator」: 校验逻辑与 `WebhookConfig` 的既有校验职责割裂, 两处分散, 弃。
- 注: 启动校验只能拦"空", 拦不住"错值" (名字配错但非空)——错值风险由 D5 日志与运维同步流程兜底。

### D5: 拦截走既有短路路径, 日志对齐既有拒收风格

- `SHORT_CIRCUIT` 返回后, endpoint 现有短路分支返回 `success(_empty_pair())` (200 空 pair, 与 `mention_strip` 剥空短路同路径), 防上游非 2xx 重推, 无需新代码。
- 拦截记 WARNING, 风格对齐「事件类型拒收/消息形态拒收」:
  `webhook 群聊未@拒收: robotKey=…, messageId=…, conversationId=…, content=…前50字(len=N)`
  作为观察有机云真实@格式的唯一窗口。

## Risks / Trade-offs

- **[有机云@格式与前缀假设不符 → 群消息全量误拦]** → 拦截 WARNING 含 content 片段, 上线首日观察日志即可发现; 2026-09-15 归档 change 已实测真实格式「@麦闪闪2 红冲是什么?」(前缀+空格), 非拍脑袋假设。
- **[robot_name 配错值 (非空) → 群聊全沉默]** → 启动校验拦不住错值; 反向信号是"拦截日志全量命中、无一条@放行", 运维侧改有机云机器人名须同步 `WEBHOOK_ROBOT_CONFIG`; fail-close 下这是有意选择的故障形态 (宁沉默勿乱语)。
- **[isGroupChat 平台字段漏报/错报 → 群消息被当单聊放行]** → 现有剥空短路同样依赖该字段, 风险不变; 通过放行日志中 `isGroupChat` 值观察。
- **[未@群消息仍创建会话映射键]** → 600s TTL 自动过期、无落库, 可忽略 (见 D1 备选分析)。
- **[静默行为变更: content 前导空白]** 「 @麦闪闪2 你好」(前有空格) → `startswith` 不命中被门禁拦; 旧行为是原文 (含@) 发布进 LLM。属改善 (打字误加空格不再触发), 但与"以@开头"的字面直觉有差异, 在此显式声明。
- **[静默行为变更: 群聊空文本]** contentType=1 且 content="" 的群聊消息, 旧路径会发布空 content 任务 (`mention_strip` 的 `original and not stripped` 判空条件对空串为 False → CONTINUE), 新路径被门禁拦 (空文本无@前缀)。属改善, 显式声明并补测试。
- **[has_mention 与 parse 在纯空白 robot_name 上的语义分叉]** parse 的空名判断用 `not robot_name` (纯空白 "  " 为 truthy, 会被误当前缀 "@" 参与匹配); `has_mention` SHALL 用 `not robot_name.strip()` 对齐前缀构造, 并补 parse/has_mention 一致性测试 (parse 不剥 ⇔ has_mention=False) 锁定单源化价值。启动校验落地后生产不可达, 单测覆盖。

## Migration Plan

- **前置 (人工)**: 核实线上 secret 实际值——repo 的 secret.yaml 无 robot_name, 但线上可能已被 out-of-band 修改 (2026-09-15 修复是否同步到集群需确认); 若线上确缺, 则 @剥离生产从未生效, 本变更一并修正。
- **部署顺序 (关键, 顺序不可颠倒)**: ① 先更新 k8s secret (repo `deploy/kubernetes/release/secret.yaml` 同步补 robot_name 与集群实际 secret 对齐) → ② 再发后端代码。方向安全: 旧代码忽略配置中多余的 robot_name 键, 先 secret 后代码无窗口期风险; 反序则新代码 import 即抛 ValueError, api + consumer 双进程 CrashLoopBackOff。
- 无数据迁移; 回滚 = revert 代码部署 (secret 中多出的 robot_name 对旧代码无害, 无需回滚 secret)。
- 上线后观察: (1) `webhook 群聊未@拒收` WARNING 的量与 content 样本; (2) @消息放行日志确认正常路径无损。

## Open Questions

(无)
