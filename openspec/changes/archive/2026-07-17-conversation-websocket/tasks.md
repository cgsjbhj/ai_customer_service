## 1. 基础设施与协议层

- [x] 1.1 后端 backend/：pyproject.toml 增加 msgpack 依赖；app/core/config.py 增加 WELCOME_MESSAGE 配置项；backend/.env.example 补充示例值（依赖：无）
- [x] 1.2 前端 frontend/：package.json 增加 @msgpack/msgpack 依赖并安装（依赖：无）
- [x] 1.3 后端 backend/proto/task_message.proto 增加 callback_url 字段，重新生成 proto/task_message_pb2.py；utils/producer.py 的 TaskPayload 与 utils/serializers.py 适配新字段（依赖：1.1）
- [x] 1.4 后端 backend/app/schemas/ws.py：定义 msgpack 消息类型枚举（客户端 auth/message/ping、服务端 auth/reply/pong）、统一响应信封 {type, code, msg, data, v}、packb/unpackb 编解码函数（依赖：1.1）

## 2. WebSocket 端点与持久化

- [x] 2.1 后端 backend/app/api/endpoints/chat_ws.py：实现 WS endpoint(/ws/chat) 鉴权状态机（UNAUTHENTICATED→AUTHENTICATED）、msgpack 二进制帧收发（receive_bytes/send_bytes）、应用层 ping/pong 心跳（90s 空闲超时关闭）、运行时错误处理（code=INTERNAL_ERROR 不关连接）；在 app/urls.py 单独挂载（免全局 get_current_user 认证）（依赖：1.4）
- [x] 2.2 后端 backend/app/api/endpoints/chat_ws.py：实现懒持久化 session_id（第 2 条消息生成 uuid4）与第 2 条会话壳同步建立（Conversation 含 #1#2 同步落库）；app/repositories/conversation.py 新增 append_messages 行锁（SELECT FOR UPDATE）追加方法（依赖：2.1）
- [x] 2.3 后端 backend/utils/consumer.py：新增 persist_stream 持久化消费者（JSON 任务 → 行锁追加落库）；backend/utils/constants.py 增加 PERSIST_STREAM / PERSIST_GROUP 常量；第 3 条+消息由 chat_ws.py 发 persist 任务（依赖：2.2）

## 3. send_message webhook 回调

- [x] 3.1 后端 backend/app/schemas/conversation.py：SendMessageRequest 增加可选 callback_url 字段；app/api/endpoints/conversations.py 的 send_message 将 callback_url 透传到 TaskPayload（依赖：1.3）
- [x] 3.2 后端 backend/utils/consumer.py：handle_task 消费者补全 answer 后，若 task 含 callback_url 则 httpx POST 回调该 URL（携带回答数据，重试 + 日志，不阻塞 Stream 消费）（依赖：3.1）

## 4. 前端 WS 客户端

- [x] 4.1 前端 frontend/src/composables/useChatWs.ts：实现 WS 连接管理（binaryType=arraybuffer）、@msgpack/msgpack 编解码、鉴权状态机（发 auth → 收 auth_ok/auth_fail）、消息收发（msg_id 配对）、应用层心跳（30s ping）、session_id 处理（第 2 条响应携带后刷新会话列表 / auth 带 session_id 续聊）（依赖：1.2）
- [x] 4.2 前端 frontend/src/views/conversations/ConversationTestView.vue：改用 useChatWs 收发消息替换 sendMessage；frontend/src/api/modules/conversation.ts 移除 pollMessages 函数；ConversationTestView.vue 移除 5 秒轮询定时器（pollTimer/startPolling/stopPolling/pollOnce）逻辑（依赖：4.1）

## 5. poll 接口移除（BREAKING）

- [x] 5.1 后端 backend/app/api/endpoints/conversations.py：删除 poll_messages 端点；backend/app/schemas/conversation.py 删除 PollMessagesRequest；backend/app/api/endpoints/conversations.py 删除 _poll_from_unread 辅助函数（依赖：4.2）

## 6. 测试

- [x] 6.1 后端测试 backend/tests/integration/test_chat_ws.py：WS 端点集成测试覆盖鉴权成功/失败、欢迎语、消息往返、懒持久化（第 1 条无 sid / 第 2 条生成 sid 含 #1）、续聊历史会话、ping/pong 心跳、运行时错误不关连接（依赖：2.3, 3.2）
- [x] 6.2 后端测试 backend/tests/：persist_stream 持久化消费者（行锁并发追加不丢失更新）+ send_message webhook 回调（携带/不携带 callback_url、目标不可达重试）测试（依赖：2.3, 3.2）
- [x] 6.3 前端测试 frontend/tests/unit/useChatWs.spec.ts：useChatWs composable 单元测试覆盖 msgpack 编解码、鉴权状态机、msg_id 请求/回复配对、session_id 出现时机处理（依赖：4.1）
