# chat-record-view Specification

## Purpose

客服侧聊天记录查看（`ChatRecordView`）前端视图的消息展示能力：在「发送内容」列对 image 消息渲染 Naive UI 图片缩略图并支持全屏预览，同群多图以 `NImageGroup` 连续翻阅；`image_url` 缺失时回退文字占位，保证历史/未采集到图的 image 消息不破版、不报错。

## Requirements
### Requirement: image 消息图片缩略图展示与预览

`ChatRecordView` 消息表格的「发送内容」列 SHALL 对 `msgtype === 'image'` 且 `image_url` 非空的消息，使用 Naive UI `NImage` 渲染固定尺寸缩略图（`object-fit: cover`），并启用点击全屏预览（preview）。同一消息弹窗（`NModal`）内的所有 `NImage` SHALL 被 `NImageGroup` 包裹，使同群图片在预览态可连续翻阅。`image_url` 为空（`null` 或空串）的 image 消息 SHALL 回退为「【图片】」文字占位，SHALL NOT 渲染 `NImage`、SHALL NOT 显示破损图标、SHALL NOT 抛错。image 消息的 `file_record_id` 字段 SHALL 在前端 TS 类型中声明，但当前视图 SHALL NOT 用其驱动展示（预留给后续 OCR / 资产溯源消费）。

#### Scenario: 有 image_url 的 image 消息渲染缩略图可预览

- **WHEN** 「发送内容」列渲染一条 `msgtype='image'`、`image_url='https://cos.../x.jpg'` 的消息
- **THEN** 该列渲染一个 `NImage` 缩略图，其 `src` 为该 URL
- **AND** 点击该缩略图弹出全屏预览

#### Scenario: 同群多图 NImageGroup 连续翻阅

- **GIVEN** 消息弹窗内有多条带非空 `image_url` 的 image 消息
- **WHEN** 用户点击其中任意一张进入预览
- **THEN** 预览态可在同群所有图片之间连续翻阅

#### Scenario: image_url 为空回退文字占位

- **WHEN** 渲染一条 `msgtype='image'` 但 `image_url` 为 `null` 或空串的消息
- **THEN** 「发送内容」列显示「【图片】」文字占位
- **AND** 不渲染 `NImage`、不显示破损图标、不抛错

#### Scenario: text 消息渲染不受影响

- **WHEN** 渲染一条 `msgtype='text'` 的消息
- **THEN** 「发送内容」列照常显示 `content` 文本，不渲染任何图片元素

#### Scenario: 优先使用 Naive UI 原生能力

- **WHEN** 实现图片展示
- **THEN** 使用 `NImage` / `NImageGroup` 原生组件
- **AND** SHALL NOT 手写 `<img>` 标签配自定义 lightbox
