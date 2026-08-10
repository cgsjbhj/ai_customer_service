# chat-analysis-item-attribution Specification

## Purpose
诉求/产品问题条目群名与客户名归属：聊天分析报告中诉求分类（demands）与产品/活动问题（items）条目，从已通过证据校验的证据消息反查来源群与客户，批量补齐群名/客户名，并在 Markdown 报告、接口响应与前端表格中展示，支持「查看聊天」跳转。

## Requirements

### Requirement: 条目来源反查

系统 SHALL 为诉求分类（demands）与产品/活动问题（items）的每个条目，从其**已通过证据校验的** `evidence_message_ids` 反查来源：取第一条 `sender_type=3`（客户）的证据消息所在的群（roomid）与发送客户（customer_wx_user_id）。反查 MUST NOT 依赖 LLM 输出的群/客户标识。

#### Scenario: 正常反查

- **WHEN** 某诉求条目证据校验后保留 `["m1", "m2"]`，且 m1 为 `sender_type=3`、位于群 r100、发送人为 wx_c001
- **THEN** 该条目 `roomid="r100"`、`customer_wx_user_id="wx_c001"`

#### Scenario: 首条证据非客户消息

- **WHEN** 某条目证据为 `["m1", "m2"]`，m1 为客服消息（sender_type≠3），m2 为客户消息
- **THEN** 该条目取 m2 的群与发送客户

#### Scenario: 无客户证据消息

- **WHEN** 某条目全部证据消息均非客户发送（或证据为空）
- **THEN** 该条目 `roomid`、`customer_wx_user_id` 为 null，条目仍保留在结果中

### Requirement: 名称补齐

系统 SHALL 用反查得到的 roomid / customer_wx_user_id 批量补齐 `room_name` / `customer_name`：room_name 经 RoomRepository 查询，customer_name 经 WecomExternalUserRepository 查询。名称补齐逻辑 MUST 抽取为共用方法，供情绪分析、诉求分析、产品问题分析三个维度复用。

#### Scenario: 补齐成功

- **WHEN** 条目 `roomid="r100"` 且 rooms 表存在该群名称为「VIP会员群」
- **THEN** 条目 `room_name="VIP会员群"`

#### Scenario: 查不到名称

- **WHEN** roomid 或 customer_wx_user_id 在主数据中无记录
- **THEN** 对应名称字段为 null，不阻断报告生成

### Requirement: 报告与接口展示

系统 SHALL 在以下位置展示条目的客户与群：

- Markdown 报告的「诉求分类」表与「产品 / 活动问题」表各增加「客户」「群」两列（参照客户情绪分析表格列序：客户在前、群在后，空值显示 `-`）
- 前端诉求分类表与产品/活动问题表各增加「客户」「群」列，fallback 为 `customer_name || customer_wx_user_id || '-'`、`room_name || roomid || '-'`
- 前端两表增加「操作」列，条目含 roomid 时显示「查看聊天」按钮，点击跳转群聊记录页（携带 collect_date 与 roomid）

demand / product-issues 接口响应 MUST 向后兼容：新增字段为纯增量，历史报告无该字段时前端正常渲染。

#### Scenario: Markdown 表格输出

- **WHEN** 报告含诉求条目（category=consultation, 客户=张三, 群=VIP会员群）
- **THEN** Markdown 诉求分类表包含该行的「张三」「VIP会员群」列值

#### Scenario: 前端跳转

- **WHEN** 用户点击产品问题表中某行的「查看聊天」
- **THEN** 路由跳转 `/chat-records?collect_date=<报告日期>&roomid=<条目roomid>`

#### Scenario: 历史报告兼容

- **WHEN** 前端加载本变更前生成的报告（JSON 中无 roomid/room_name/customer_* 字段）
- **THEN** 客户/群列显示 `-`，操作列显示 `-`，页面无报错
