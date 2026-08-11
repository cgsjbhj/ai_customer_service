# chat-record-export Specification

## Purpose
群聊记录按采集日期全量导出为 xlsx 的能力：后端提供导出接口把某一日全部群的全部消息导出为 Excel，前端群聊记录列表提供导出按钮触发浏览器下载，补齐客服运营「查看 → 留档/外发」链路的最后一环。
## Requirements
### Requirement: 导出接口

系统 SHALL 提供 `POST /chat-records/export` 接口，入参 `{collect_date}`（为空字符串时 SHALL 默认取前一天，与群聊列表接口一致），导出该采集日期**全部群**的**全部消息**，MUST NOT 分页截断，MUST NOT 限定单个群。导出顺序 SHALL 按群 ID（roomid）升序，群内按消息原序平铺。响应 MUST 遵循统一 `{code, msg, data}` 契约：`data` 为 `{filename, content_base64}`，其中 content_base64 为 xlsx 文件字节的 base64 编码，filename 形如 `chat_records_{collect_date}.xlsx`。系统 MUST 复用既有 openpyxl 生成 Excel，MUST NOT 引入新的第三方依赖，MUST NOT 使用 `StreamingResponse` 等特例响应。接口 MUST 受登录鉴权保护，与同模块其他端点一致。

#### Scenario: 导出当日全部群全部消息

- **WHEN** 某采集日期有 3 个群、各 50/100/200 条消息，而群聊列表分页每页仅显示 20 条
- **THEN** 调用导出接口返回的 Excel 包含全部 350 行消息（序号 1–350），不因列表分页而截断

#### Scenario: collect_date 为空默认前一天

- **WHEN** 调用导出接口未传 collect_date 或传空字符串
- **THEN** 导出的是前一天的群聊记录

#### Scenario: 当日无数据

- **WHEN** 指定采集日期无任何群聊记录
- **THEN** 返回的 Excel 仅含表头行、无数据行，接口仍返回 code=0

#### Scenario: 鉴权缺失

- **WHEN** 未携带有效登录凭证调用导出接口
- **THEN** 请求被拒绝（401）

### Requirement: 导出列与格式化

Excel 首行 MUST 为表头，列依次固定为：序号、群名称、采集日期、发送人、发送人类型、发送内容、消息时间。序号 MUST 跨群连续递增（从 1 起，不按群重置）。各单元格 MUST 为格式化后的文本：

- **群名称**：取群名，为空取群 ID，仍为空填 `-`。
- **采集日期**：`yyyy-MM-dd`。
- **发送人**：取发送人名称，为空取发送人 ID，仍为空填 `-`。
- **发送人类型**：`1→机器人`、`2→员工`、`3→客户`、其他→`未知`。
- **发送内容**：`msgtype='image'` 的消息填图片下载地址（image_url）；image_url 为空填 `-`。非 image 消息填 content 原值，content 为空时留空字符串。
- **消息时间**：毫秒时间戳转东八区 `YYYY-MM-DD HH:MM:SS`。

#### Scenario: image 消息发送内容填图片下载地址

- **WHEN** 一条 `msgtype='image'`、`image_url='https://cos.example/x.jpg'` 的消息
- **THEN** 该行「发送内容」列为该下载地址

#### Scenario: image 消息无下载地址填占位

- **WHEN** 一条 `msgtype='image'` 但 `image_url` 为 null 或空串的消息
- **THEN** 该行「发送内容」列为 `-`

#### Scenario: 发送人类型枚举转中文

- **WHEN** 一条 sender_type=2 的消息
- **THEN** 该行「发送人类型」列为「员工」（sender_type 1→机器人、3→客户、其他→未知）

#### Scenario: 发送人名称缺失回退发送人 ID

- **WHEN** 一条消息发送人名称为空、发送人 ID 为 `staff123`
- **THEN** 该行「发送人」列为 `staff123`

#### Scenario: 消息时间格式

- **WHEN** 一条消息原始时间戳为毫秒，对应东八区 2026-08-09 09:01:22
- **THEN** 该行「消息时间」列为 `2026-08-09 09:01:22`

#### Scenario: 序号跨群连续递增

- **WHEN** 第 1 个群 50 条消息、第 2 个群 100 条消息
- **THEN** 第 1 个群的行序号为 1–50，第 2 个群的行序号为 51–150，连续不重置

### Requirement: 前端导出按钮

前端群聊记录列表页 SHALL 在群聊列表上方提供「导出当日记录」按钮。未选择采集日期时按钮 SHALL 处于禁用态。点击 SHALL 以当前选中日期（ISO 字符串）调用导出接口，将响应中的 content_base64 解码为 Blob 并以 filename 触发浏览器下载。导出请求进行中按钮 SHALL 显示 loading 且不可重复触发，请求结束后恢复。下载逻辑 MUST 复用既有 base64→Blob→a.download 模式（与超时会话导出、报告 Markdown 下载一致），MUST NOT 自建新的下载工具。

#### Scenario: 未选日期按钮禁用

- **WHEN** 用户尚未选择采集日期
- **THEN** 「导出当日记录」按钮禁用、不可点击

#### Scenario: 点击导出触发下载

- **WHEN** 用户选定某日期后点击「导出当日记录」
- **THEN** 浏览器下载名为 filename 的 xlsx 文件，内容为该日期全部群全部消息

#### Scenario: 导出中 loading 态

- **WHEN** 导出接口请求进行中
- **THEN** 按钮显示 loading 且不可重复点击，请求结束后恢复可点击

