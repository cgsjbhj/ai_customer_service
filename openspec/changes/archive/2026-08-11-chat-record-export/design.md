## Context

本 change 复刻既有 `timeout-conversation-excel-export` 导出范式（POST 端点 → openpyxl 生成 xlsx → base64 → 统一 `{code,msg,data:{filename,content_base64}}` 响应），把它套用到群聊记录域。数据源是 `ChatRecordDay`（按 `collect_date + roomid` 维度存一行，消息存为 `messages_json` JSON 数组），单条消息字段含 `from_user / from_user_name / msgtype / content / msgtime(原始毫秒 int) / sender_type(int) / image_url`；群名、采集日期在记录行上（`room_name / collect_date`）。动机见 proposal.md - Why。

前端下载链路已由超时会话导出与报告 Markdown 下载确立（base64→Blob→a.download），本 change 复用，不自建。

## Goals / Non-Goals

**Goals:**

- 当日全部群全部消息一次性导出为 xlsx，列与格式对齐需求。
- 前后端严格隔离，后端新增导出端点/service/repository 方法，前端新增 API 函数与按钮。
- 契约、依赖、下载模式全部对齐既有导出先例，零新依赖。

**Non-Goals:**

- 不做单群导出（导出范围已由需求方决策为「当日所有群」）。
- 不引入流式响应或异步导出任务（对齐既有内存生成模式；单日量级项目可接受）。
- 不支持 CSV 等其他格式。
- 不修改任何既有端点或既有 spec（chat-record-view 现有 requirements 不变）。
- 不负责 `image_url` 的落地（依赖 `chat-image-to-cos` change；本 change 只兼容其可能为 null）。

## Decisions

### Decision 1: 导出范围 = 当日全部群（非单群）

需求列含「群名称 + 采集日期 + 序号」——单群导出时群名/日期每行重复、序号也失去多群平铺意义。经与需求方确认（AskUserQuestion），导出范围为「当日全部群」，按钮置于群聊列表页顶部，接口参数仅 `collect_date`。

- **备选 A（单群，按钮放消息弹窗）**：被否，理由如上。
- **备选 B（两者都支持，roomid 可选）**：被否，避免接口语义二义 + 双按钮带来的额外测试面，需求方未要求。

### Decision 2: 格式 = xlsx + base64 统一响应（非 StreamingResponse / CSV）

完全复刻 `timeout-conversation-excel-export`：openpyxl 生成 xlsx → `base64.b64encode` → 包进 `ApiResponse`，前端解码 Blob 下载。

- **备选（StreamingResponse 直返文件流）**：被否——会破坏项目统一 `{code,msg,data}` 响应契约与既有鉴权/错误码体系，且既有导出已否决该路径。
- **备选（CSV）**：被否——需处理中文 BOM、无样式、且偏离既有范式需新建生成逻辑。

### Decision 3: 新增 repository 全量查询方法，不复用分页 `list_groups`

现有 `ChatRecordRepository.list_groups` 是分页查询、`get_by_date_and_room` 是单行查询，均不适合「当日全部群全量」。新增 `list_all_by_date(collect_date) -> List[ChatRecordDay]`：`select(ChatRecordDay).where(collect_date == ...).order_by(roomid.asc())`，导出不额外过滤 `CollectionTracker` 状态（存在记录即有数据，导出可见）。

### Decision 4: 空值占位规则对齐前端 `ChatRecordView`

发送内容列：image 消息填 `image_url`（null 填 `-`）；非 image 填 `content`（空留空串，与前端非图片回退一致，不自造【表情】【文件】等占位）。发送人列：`from_user_name → from_user → "-"`。群名称：`room_name → roomid → "-"`。与既有 `chat_analysis_export` 用 `-` 占位的先例一致。

### Decision 5: 消息时间复用 `chat_record.py` 的 `YYYY-MM-DD HH:MM:SS` 格式化

代码库存在两个同名 `_format_msgtime`：`app/api/endpoints/chat_record.py` 输出 `YYYY-MM-DD HH:MM:SS`（符合本需求），`app/services/chat_analysis_export.py` 输出 `MM-DD HH:mm:ss`（超时会话用）。导出 service SHALL 使用前者格式，MUST NOT 误用后者。

- **可选优化**：将 `YYYY-MM-DD HH:MM:SS` 版本抽到公共位置（如 `app/core/datetime.py`）消除重复。非强制——由实现方判断是否顺手抽取，若不抽取须在导出 service 内本地实现该格式，并通过单测锁定格式。

## Risks / Trade-offs

- **[单日数据量 → 内存生成 xlsx + base64 走 JSON 响应体偏大]** → 与既有超时会话导出同模式（项目已接受该量级）。群聊记录单日典型量级（数十群 × 数百消息 ≈ 万行）openpyxl 内存生成可承受；极端大量（数万行）列为已知边界，暂不引入流式/异步任务，未来若出现再评估。
- **[image_url 依赖 chat-image-to-cos change 未 apply]** → 导出逻辑兼容 null（Decision 4 填 `-`），功能不阻塞；待 COS change apply 后图片列才有真实下载地址。
- **[两个 `_format_msgtime` 易混用]** → Decision 5 明确锁定格式 + 单测断言 `YYYY-MM-DD HH:MM:SS`，code review 复查。

## Migration Plan

纯新增：1 个导出端点 + 1 个 service + 1 个 repository 方法 + 1 个前端按钮，无数据迁移、无 schema 变更、无既有行为改动。回滚 = 移除上述新增物即可，无副作用。

## Open Questions

无。关键决策（导出范围、格式、空值策略）已通过 AskUserQuestion 与需求方收敛。
