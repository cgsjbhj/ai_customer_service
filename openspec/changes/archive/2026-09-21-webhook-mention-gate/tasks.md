## 0. 部署前置 (人工核实 + secret 同步, 先于代码合入执行)

- [x] 0.1 核实线上 k8s secret 中 `WEBHOOK_ROBOT_CONFIG` 实际值是否含 robot_name → **已确认 (2026-09-21 用户核实): deploy/ 即线上真实情况, 无 robot_name; 即 @剥离自 2026-09-15 修复以来在生产从未生效** (config.py 默认值被生产 env 覆盖, 该修复仅对本地/测试环境生效), 本变更一并修正
- [x] 0.2 `deploy/kubernetes/release/secret.yaml` 的 `WEBHOOK_ROBOT_CONFIG` JSON 补 `robot_name` 键 (与集群实际 secret 对齐); 部署顺序: 先 secret 后代码, 反序新代码 import 即抛 ValueError 双进程 CrashLoop

## 1. 前缀判定单源化 (MentionParser)

- [x] 1.1 `app/utils/mention_parser.py` 新增静态方法 `has_mention(content, robot_name, is_group_chat) -> bool`: 非群聊/空内容/**robot_name 去除首尾空白后为空** 恒 False (空名判断 SHALL 用 `not robot_name.strip()`, 与前缀构造对齐); 否则判断 content 是否以 `@{robot_name.strip()}` 开头 (带空格与不带空格均命中)
- [x] 1.2 `parse` 改为内部复用 `has_mention` 做前置判断, 剥离语义不变; 补 `tests/unit/` 用例覆盖 has_mention 全部场景 (@开头带/不带空格、仅@、@非本机器人、@在中间、单聊、未配置机器人名、**纯空白机器人名**、空内容)
- [x] 1.3 补 parse/has_mention 一致性测试: 对上述全部输入断言 `parse(content) != content ⇔ has_mention(...) == True` (锁定单源化, 防两方法未来漂移)

## 2. 启动校验 (WebhookConfig)

- [x] 2.1 `app/core/webhook_config.py` 将 `_validate_robot_names` 扩展并更名为 `_validate_robot_name_rules`: 先校验各 robot 的 `robot_name` 非空 (缺失/**纯空白**抛 ValueError, 错误信息含 robotKey), 再保留既有互为前缀校验
- [x] 2.2 适配既有用例: `tests/unit/test_webhook_config.py` 的 `test_empty_robot_name_skipped` 与 `test_missing_robot_name_skipped` 反转为抛错断言 (assert ValueError 且信息含 robotKey); 既有互为前缀两条用例在新校验下原样通过, 无需改动

## 3. 门禁 stage (MentionGateStage)

- [x] 3.1 `app/services/webhook_pipeline.py` 新增 `MentionGateStage` (`name="mention_gate"`): 单聊直接 CONTINUE; 群调用 `MentionParser.has_mention` 判定, 命中 CONTINUE, 未命中记 WARNING (含 robotKey/messageId/conversationId/content 前50字+len) 并返回 SHORT_CIRCUIT
- [x] 3.2 `app/api/endpoints/conversations.py` 责任链组装处插入: `image_merge → mention_gate → mention_strip → injection_detect → publish`

## 4. 集成测试 (tests/integration/test_webhook_api.py)

- [x] 4.1 适配既有用例: `test_payload_carries_sender_id_user_id` 的 content `"你好"` + `isGroupChat=True` 在门禁后不再发布——改为 `@麦闪闪2 你好` 前缀 (保持原断言 payload["user_id"]==12345 与 client 不变)
- [x] 4.2 拦截用例: 群聊无@文本 (以事故样本「万亿团餐大洗牌…」为内容) 返回 200 空消息对、无任务发布; 日志断言含「webhook 群聊未@拒收」**且含 robotKey/messageId/content 片段字段** (对齐 spec 日志契约, 不只断言关键词)
- [x] 4.3 放行用例: 群聊 `@麦闪闪2 红冲是什么?` 正常发布任务且 content 剥离为正文; 群聊不带空格 `@麦闪闪2红冲是什么?` 同样放行
- [x] 4.4 边界用例: 群聊@在文本中间被拦; 群聊仅@无正文维持剥空短路 (现状); 群聊@非本机器人 (`@其他同事 你好`) 被拦; 群聊空文本 (contentType=1, content="") 被拦; 单聊无@与单聊@开头均放行 (后者不剥离)
- [x] 4.5 fail-close 用例 (构造手段: patch `app.api.endpoints.conversations` 的 `webhook_config.resolve` 返回无 robot_name 的 entry——模块级单例 import 时已校验, 只能运行时注入绕过): 群聊拦截、单聊放行

## 5. 验证与收尾

- [x] 5.1 `cd backend && .venv/bin/python3 -m pytest` 全量通过; `ruff format` + `ruff check` 无错误无警告
- [x] 5.2 对照 specs 两个 spec 文件的 scenario 逐条核对测试覆盖, 确认无遗漏
