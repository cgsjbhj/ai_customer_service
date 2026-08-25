## Context

`send_message` 的 webhook 模式（`req.robotKey` 存在）经 `_send_message_webhook` 处理：IP 白名单 → `webhook_config.resolve(robotKey)` → 会话映射 → 用户匹配 → `handle_image_merge` → `publish_task`。当前 `content` 全程原样透传，群聊中 `@机器人名` 前缀会原样进入 agent。

机器人名来源：`WEBHOOK_ROBOT_CONFIG`（`app/core/config.py`）目前每项只含 `agent_id`/`send_source`/`access_key`/`access_secret`/`api_base_url`，无机器人名。

死代码现状：`_call_agent`（`conversations.py:359`）无任何调用方；`create_conversation` 端点 + `CreateConversationRequest` + 前端 `createConversation` 均无生产调用方（前端「新建会话」走 `wsConnect()` 懒持久化）。但 `create_conversation` 端点被 `tests/integration/test_conversations.py` 8 处当测试 fixture 使用，删除需同步迁移测试。

## Goals / Non-Goals

**Goals:**
- 群聊消息在进入 agent 前剥离开头的 `@机器人名` 前缀，兼容带/不带空格两种格式。
- 删除无调用方的死代码，保持代码库整洁。
- 建立 `WebhookPipeline`（责任链），作为后续三个 change（webhook-message-filter / image-text-pairing / image-multimodal-agent）挂载 stage 的共享基础。

**Non-Goals:**
- 不处理图片占位过滤、非客户过滤、图文多模态（属 Change 2）。
- 不引入新的消息配对/延迟机制（`ImageTextPairStage` 的 `DEFERRED` 续跑语义归 `image-text-pairing` change 定义，本 change 只预留 `StageResult.DEFERRED` 枚举值）。
- 不改动 `get_agent_graph`（仍被 `runner.call_agent` 使用）。

## Decisions

### 1. 解析类放 `app/utils/mention_parser.py`

`MentionParser` 是纯字符串变换（无 DB/外部依赖），放 `app/utils/` 与 `security.py`、`wecom_api_client.py` 同层。

- 备选：放 `app/services/`。否决——`services/` 下同类都是带 DB 的业务服务，此处无事务/编排，纯函数放 utils 更贴合「工具函数无状态」定位，且便于单测。

### 2. 解析算法用 `startswith` + `lstrip`，不用正则

```python
@staticmethod
def parse(content: str, robot_name: str, is_group_chat: bool) -> str:
    if not is_group_chat or not content or not robot_name:
        return content
    prefix = f"@{robot_name.strip()}"
    if not content.startswith(prefix):
        return content
    return content[len(prefix):].lstrip()
```

- 备选：正则 `re.sub(rf"^@{robot_name}\s*", "", content)`。否决——需求明确是「开头前缀」，`startswith` 更直白，且规避 robot_name 含正则特殊字符需转义的风险；`lstrip()` 一次兼容带/不带空格。
- `robot_name.strip()`：配置值若带首尾空格，`startswith(f"@{robot_name}")` 会静默不匹配，故入参先 strip 兜底。

### 3. 机器人名放 `WEBHOOK_ROBOT_CONFIG` 每项，`robot_name` 字段

在 `config.py` 的 `WEBHOOK_ROBOT_CONFIG` 每个 robotKey 项新增 `robot_name`。该配置是 `Dict[str, Dict[str, Any]]` 字典默认值，**非必填 `Field(...)`**，不触发「新增必填 Settings 字段同步 .env/k8s」清单。

- 备选：全局单一常量。否决——需支持多机器人，`robot_name` 跟随 robotKey 天然支持多机器人、且随 `webhook_config.resolve(robotKey)` 一并取得。

### 4. 剥离点：`WebhookPipeline` 的 `MentionStripStage`（责任链第三链节）

剥离逻辑封装为 `MentionStripStage`（实现 `WebhookStage` 接口），挂在 pipeline 的「图片两段合并」之后、「图文配对」之前。stage 内取 `ctx.config_entry.get("robot_name", "")` 对 `ctx.request.content` 剥离；剥离后为空则返回 `StageResult.SHORT_CIRCUIT`（不发任务）。

- 备选：放 consumer（`WebhookAgentConsumer`）里。否决——剥离应在入口完成，保证落库的 `question` 与 agent 拿到的 content 一致是干净文本。
- 备选：内联在 `_send_message_webhook` 里写 `if/else`。否决——本 change 同时建立 `WebhookPipeline` 责任链，剥离作为独立 stage 更符合「开闭原则」，也避免四个 change 都改 `_send_message_webhook` 同一段代码。

### 5. 死代码删除范围

- 删 `_call_agent`（`conversations.py`）：0 调用方，`get_agent_graph` 保留。
- 删 `create_conversation` 端点 + `CreateConversationRequest` + 前端 `createConversation` 封装：均无生产调用方，`_send_message_jwt` 已内置「会话不存在则自动创建」。
- 测试迁移：`create_conversation` 被 `tests/integration/test_conversations.py` 8 处当 fixture，删除后 setup 改走 `_send_message_jwt` 自动建会话 + webhook 路径建会话断言（见 tasks 6.4）。

### 6. `WebhookPipeline` 用责任链（Chain of Responsibility）实现

`_send_message_webhook` 当前把「传输/身份前置」和「消息内容处理」混在一个函数里，四个 change（filter / strip / pair / multimodal）都要往同一段插步骤。将「消息内容处理」段抽象为责任链，每个处理步骤封装为独立 `WebhookStage`，显式声明顺序，后续 change 只新增 stage、不改入口函数。

**阶段协议**（对齐 `consumer/base_consumer.py` 的 `BaseConsumer` + `ConsumerResult` 风格）：

- `StageResult`：`CONTINUE`（继续下一链节）/ `SHORT_CIRCUIT`（终止，返回占位响应，不发布）/ `DEFERRED`（挂起，本次不发布，由产生该结果的 stage 负责后续续跑）。
- `WebhookContext`：贯穿链的共享可变上下文（`config_entry`/`agent_id`/`send_source`/`robot_key`/`session_id`/`user_id`/`sender_name`/`request`）。
- `WebhookStage`：抽象基类，`name` + `async def process(ctx) -> StageResult`。
- `WebhookPipeline`：持有有序 stage 列表，`run(ctx)` 顺序遍历，遇非 `CONTINUE` 即返回。

**本 change 建立的链**（当前只存在 merge/strip/publish 三个处理步骤）：

```
ImageMergeStage → MentionStripStage → PublishStage
```

**四 change 全量后的规范顺序**（统一契约，其余 stage 由对应 change 挂载）：

| change | stage | 说明 |
|---|---|---|
| webhook-message-filter | `SenderFilterStage` + 改 `ImageMergeStage` | 非客户过滤；图片占位短路 |
| extract-robot-mention-cleanup（本）| `MentionStripStage` | 剥 @，剥后空短路 |
| image-text-pairing | `ImageTextPairStage` | 配对；待配对 → DEFERRED |
| image-multimodal-agent | 不改 pipeline | 只动 agent 内部 + consumer |

- 备选：继续内联在 `_send_message_webhook`。否决——四个 change 同改一个函数，apply 顺序决定谁先谁后，锚点（`handle_image_merge` 之后、`publish_task` 之前）在 pairing 引入 5s 缓冲后失效。
- 备选：纯管道（Pipes-and-Filters，无条件全执行）。否决——需要 `SHORT_CIRCUIT`（过滤非客户、剥后为空不发布）语义，责任链带短路更贴合。

**边界**：`StageResult.DEFERRED` 的续跑语义（ZSET 到期后从哪一 stage 续跑）由 `image-text-pairing` change 定义；本 change 只预留枚举值，`WebhookPipeline.run` 对 `DEFERRED` 视为「终止本轮、已挂起」。

### 7. 来源标记 `client`：跟随 robotKey 配置，落库到 `Conversation.client` 列

webhook 消息来源标记，用于消费者落库时区分消息来源（如有机云企业微信 `yjy_wework`）。

- `WEBHOOK_ROBOT_CONFIG` 每个 robotKey 项新增 `client` 字段（字符串，如 `yjy_wework`），随 `webhook_config.resolve(robotKey)` 一并取得。
- `WebhookTaskPayload` 新增 `client: str = ""`，`publish_task` 写入；消费者 `_write_conversation` 建会话时写入 `Conversation.client` 列。
- `Conversation` 新增 `client` 列（`String(64)` 默认空），新增 Alembic migration。
- JWT 路径不写 `client`（默认空串），仅 webhook 路径按 robotKey 配置填充。

- 与 `send_source`（int，发送源）区别：`client` 是可读字符串的平台级来源标识，`send_source` 保持现状。
- 与 `webhook-message-filter` 的 `client_type`（int，`wecom_external_users` 用户来源）区别：`client` 是会话/消息级来源，`client_type` 是用户记录级来源，二者维度不同，命名需在注释里区分。

### 8. `WebhookContext` 字段读写契约

`WebhookContext` 是贯穿责任链的共享上下文，但并非所有字段对 stage 开放写权限。为避免后续 change 挂载 stage 时出现「改了不该改的字段」的静默 bug，本 change 即冻结各字段读写契约：

| 字段 | 权限 | 来源与语义 |
|---|---|---|
| `config_entry` | R | robotKey 解析出的配置字典（含 `robot_name`/`client`/`agent_id`…） |
| `agent_id` | R | 派生自 `config_entry` |
| `send_source` | R | 同上 |
| `robot_key` | R | 外部系统标识 |
| `session_id` | R | `resolve_session` 结果 |
| `user_id` | R | 有机云 `senderId` 原值（str 接收 → `int()` 入 context，非数字兜底 0），不再取 `match_user` 结果 |
| `sender_name` | R | 有机云 `senderName` 原值，请求快照原样承载 |
| `request.content` | **W** | 链上唯一可写字段：合并/剥离/配对的结果一律写回此处，供下游 stage 消费 |
| `request` 其余字段 | R | `messageId`/`type`/`isGroupChat`/`pic` 等请求快照，禁止 stage 修改 |

**链上契约**：stage 之间通过 `ctx.request.content` **单向流水线**传递「当前内容」——每个 stage 读入 `ctx.request.content`，产出写回 `ctx.request.content`，下游一律以最新值继续。任何 stage 若要透传自身内部状态（如 `ImageTextPairStage` 的配对标记），必须先显式新增 `WebhookContext` 字段并在此表登记，禁止临时往 `config_entry` 或 request 快照里塞私有状态。

- 理由：责任链的扩展性不在「能加 stage」，而在「stage 间靠什么通信」。把跨 stage 依赖收敛到单一可写字段 `content`，使 `MentionStripStage` 与未来 `ImageTextPairStage` 的输入输出完全可预测，杜绝隐式耦合。

### 9. `WebhookPipeline.run` 的最小返回契约（含 `DEFERRED` 分流）

`run(ctx)` 的返回值在本 change 定死，后续 change 不得修改其契约：

```python
async def run(self, ctx: WebhookContext) -> StageResult:
    """顺序执行 stage；返回第一个非 CONTINUE 的 StageResult，全部通过则返回 CONTINUE。"""
    for stage in self._stages:
        result = await stage.process(ctx)
        if result is not StageResult.CONTINUE:
            return result
    return StageResult.CONTINUE
```

`_send_message_webhook` 的分流固定为两条（现有 merged is None 分支语义复用）：

| `run` 返回值 | endpoint 行为 |
|---|---|
| `SHORT_CIRCUIT` | 返回占位空响应（等同现有「图片合并第一阶段短路」） |
| `DEFERRED` | **同样返回占位空响应**；续跑由产生该结果的 stage 自行负责，endpoint 不感知 |
| `CONTINUE` | 返回成功响应（含剥离后 content） |

- 理由：本 change 虽不产生 `DEFERRED`，但必须在入口现在就定死「endpoint 对 DEFERRED 就是占位响应」这一层，否则 `image-text-pairing` 挂载时 pipeline 返回值和 `_send_message_webhook` 分流都要再改一遍——违背「后续只加 stage、不改入口」的初衷。`DEFERRED` 的续跑机制（ZSET 到期后从哪一 stage 续、如何重入 pipeline）仍归 `image-text-pairing` 定义，但入口返回值契约属于本 change。

### 10. `WebhookService` 与 stage 的层次关系（逻辑下沉）

重构后禁止出现「`endpoint → pipeline → stage → WebhookService`」的双编排层。采用**逻辑下沉**：

- `ImageMergeStage(db: AsyncSession)`：把 `WebhookService.handle_image_merge` 的方法体内联进 stage，不再包一层 service 方法。
- `PublishStage`：把 `WebhookService.publish_task` 的逻辑内联（构造 `WebhookTaskPayload` + `RedisStreamProducer` 发布），stage 直接持依赖。
- `WebhookService` **删除 `handle_image_merge` 与 `publish_task`**，瘦身仅保留 `resolve_session`（会话前置查询，仍由 endpoint 在 pipeline 之外调用）。`match_user` 一并删除（见 Decision 14）。
- 现有 `tests/unit/test_webhook_image_merge.py` 随之迁移为对 `ImageMergeStage` 的单测（断言同语义）。

**层次终态**：

```
endpoint(_send_message_webhook)
  ├─ WebhookService：resolve_session（会话前置，pipeline 之外）
  └─ WebhookPipeline.run(ctx)
       ├─ ImageMergeStage   （内联原 handle_image_merge）
       ├─ MentionStripStage （内联剥离逻辑）
       └─ PublishStage      （内联原 publish_task）
```

- 备选：`ImageMergeStage(svc)` 构造注入 WebhookService。否决——`handle_image_merge` 仍是 service 方法时，pipeline 只是「把 endpoint 的调用搬到 stage 里」，`WebhookService` 退化为方法袋子，编排逻辑依旧分散，后续 change 改 stage 仍会动 service。逻辑下沉后 `WebhookService` 职责单一（会话查询），stage 职责单一（内容处理）。

### 11. `MentionStripStage` 模块归属

`MentionStripStage` 锁定放 `app/services/webhook_pipeline.py`，与 `StageResult`/`WebhookContext`/`WebhookStage`/`WebhookPipeline` 同模块。

- 理由：`MentionStripStage` 是纯逻辑 stage（仅调 `MentionParser.parse`，无 DB/外部依赖），与 pipeline 基础设施同层便于单测、且组装处（pipeline 构造列表）与 stage 定义同文件，import 无环。
- **后续约定**：后续 change 新增 stage（`SenderFilterStage`/`ImageTextPairStage`）同样按需放 `webhook_pipeline.py` 或相邻 `app/services/webhook_stages/` 子包，但**组装列表只允许在 `_send_message_webhook` 一处构造**，不得让 stage 自注册、不得在 pipeline 内部散落注册点。

### 12. `client` 与 `send_source` 的长期关系

现状核对：`send_source`（int）当前在 consumer 只读出来打日志，不落库、不参与任何业务决策。

- `send_source` 语义冻结为「发送通道标识」，本 change 不废弃（涉及历史 task payload 与 YJY 适配器契约，废弃需单独 change）。
- `client`（str）定位为「**平台级来源标识**」，是未来来源维度的演进载体（如区分 `yjy_wework` 等外部平台），仅落库、不改 task payload 的发送逻辑。
- **长期演进**：若后续某 change 证明 `client` 已覆盖 `send_source` 的全部用途，届时再走独立 change 废弃 `send_source`；本 change 起二者并存，新增来源时优先填 `client`，不双写。
- 模型层注释保留（区分 `send_source`/`client`），此处补充 design 级说明，防止后续开发者「新增来源不知道该写哪个字段」而双写或漏写。

### 13. 多机器人名前缀约束与 `parse` 边界判定

**a) 配置约束（fail-fast）**：同一 `WEBHOOK_ROBOT_CONFIG` 内，各 robotKey 的 `robot_name` 不得互为前缀。`webhook_config` 初始化时校验，违反即抛配置错误。

**b) `parse` 运行时边界判定**：`@名` 后必须是「空格或串尾」才算命中本机器人；剥离后剩余内容若以非空格字符开头，视为 `@` 的是名字更长的其他机器人，不剥离：

```python
@staticmethod
def parse(content: str, robot_name: str, is_group_chat: bool) -> str:
    if not is_group_chat or not content or not robot_name:
        return content
    prefix = f"@{robot_name.strip()}"
    if not content.startswith(prefix):
        return content
    rest = content[len(prefix):]
    if rest and not rest[0].isspace():
        # 例：robot_name="客服" 收到 "@客服小助手 你好" → rest 首字符非空格 → @ 的是别的机器人，不剥
        return content
    return rest.lstrip()
```

- 效果：`robot_name` 互为前缀时不再误剥（`@客服小助手` 对 `客服` 安全降级为不剥离），且不破坏原有全部场景——`@客服 你好`（空格）、`@客服你好`（无空格）、`@客服`（串尾剥空）行为与先前一致。
- 备选：仅配置校验、不做运行时判定。否决——配置校验防的是「配置写错」，运行时判定防的是「后续加新机器人时未过校验 / 校验遗漏」的纵深防御，两者缺一会在真实消息上静默误剥。

### 14. `senderId` 纯数字原值透传（含删除 `match_user`）

**入口 schema**：
- `SendMessageRequest` 新增 `senderId: Optional[str] = None`（webhook 模式专用）
- `WebhookRequest` 新增 `senderId: str = ""`（与 `conversationId` 同风格，有机云驼峰字段名）
- `_send_message_webhook` 构造 `WebhookRequest` 时透传 `senderId=req.senderId or ""`

**链路与类型**（`user_id` 全程 `int`，无类型迁移）：

```
WebhookContext.user_id = int(senderId) if senderId else 0   # str→int，异常兜底 0
        → PublishStage → WebhookTaskPayload.user_id: int     # 不变
        → 消费者 task.get("user_id", 0)
        → call_agent(..., user_id, ...)                      # runner.py 签名 int 不变
        → _write_conversation 落库 Conversation.user_id: Integer  # 列不变
```

- **变更收窄**：`WebhookTaskPayload`、`call_agent`、`Conversation.user_id` 三处类型全部不动，比「user_id 改 str」方案少了整块类型迁移与 JWT 连坐。
- **JWT 路径零影响**：JWT 仍存 `users.id` int；webhook 从 `user_id=0` 哨兵改为存 `int(senderId)`，同一列两种 int 语义并存，靠 `client`/`send_source` 区分来源。
- **`int(senderId)` 转换兜底**：senderId 为空串或非数字时记 warning 并落 0，避免非预期输入打爆链路（有机云保证纯数字，此兜底仅为纵深防御）。
- **删除 `match_user`**：`user_id` 改 senderId 原值后，`WebhookService.match_user` 的返回值（内部 id）不再被消费，按 name 匹配本就与唯一键 `wx_user_id` 错位，删除方法及其调用（`_send_message_webhook` 中 `await svc.match_user(req.senderName)`）。`WebhookService` 仅保留 `resolve_session`。
- **与兄弟 change 衔接**：webhook-message-filter 的非客户过滤如需「判断发送者是否客户」，由该 change 自己基于 `senderId`/`wx_user_id` 重建匹配（届时按唯一键，比现在的 name 匹配更准），本 change 不为其留半死代码。

## Risks / Trade-offs

- [剥离后为空串（如只发 `@机器人名`）] → `MentionStripStage` 返回 SHORT_CIRCUIT，与 `handle_image_merge` 返回 None 的短路语义一致。
- [`@别人` 或 `@` 不在开头] → `startswith` 仅匹配本机器人名开头，天然不误剥，原样透传。
- [`robot_name` 未配置] → `parse` 直接返回原 content，安全降级不误伤。
- [多机器人场景 robot_name 不一致] → 按当前 robotKey 取各自 robot_name，互不影响。
- [`robot_name` 带首尾空格] → `parse` 内先 `strip()`，避免静默不匹配。
- [责任链引入新抽象的成本] → 当前阶段仅 3 个 stage，`WebhookPipeline` 是薄封装（一个有序列表 + for 循环），不引入插件注册/泛型，避免过度设计。
- [删除 `create_conversation` 端点破坏测试] → 见 tasks 6.4，测试 setup 改走 `_send_message_jwt` 自动建会话 + webhook 路径建会话断言。
- [senderId 非数字/为空] → Decision 14 的 `int()` 兜底 0 并记 warning，纵深防御，不打断链路。
- [删除 `WebhookService.handle_image_merge`/`publish_task`/`match_user` 动到既有测试] → `tests/unit/test_webhook_image_merge.py` 迁移为 `ImageMergeStage` 单测，断言语义不变；`match_user` 引用同步核对清理（Decision 10/14）。
- [删除 `match_user` 与兄弟 change 的潜在依赖] → webhook-message-filter 如需用户类型判定，由该 change 基于 `senderId`/`wx_user_id` 重建匹配，本 change 不为其留半死代码（Decision 14）。
- [`client` 与 `send_source` 双来源字段并存的技术债] → Decision 12 已定「并存、`client` 优先、废弃需独立 change」，避免双写。
- [机器人名互为前缀（如 `客服` / `客服小助手`）] → Decision 13 双保险：配置启动校验 fail-fast + `parse` 边界判定运行时兜底，`@客服小助手` 对 `客服` 不误剥。
