# Spec Delta

## Purpose

超时提醒规则（普通分档 + 值班）的群范围绑定契约：范围字段存储格式、旧格式兼容、保存校验与"关键词 ∪ 群负责人"命中判定。

## ADDED Requirements

### Requirement: 规则范围绑定存储契约

普通与值班规则 SHALL 支持两个可选范围字段：`room_keywords`（字符串数组）与 `owner_wx_ids`（字符串数组，在职员工 wx_user_id）。读取 SHALL 兼容旧格式——不含 `room_keywords` 但含非空单值 `room_keyword` 的存量规则等价于 `room_keywords=[room_keyword]`。保存时 SHALL 与旧字段合并、去空、去重后仅以 `room_keywords` 写回。

#### Scenario: 旧格式规则按单关键词解析

- **WHEN** 存量规则仅含 `room_keyword="央厨"`（本变更上线前保存）
- **THEN** 该规则按 `room_keywords=["央厨"]` 解析，群名含「央厨」的群命中，其余群不命中

#### Scenario: 保存时归一为多选格式

- **WHEN** 保存一条同时携带 `room_keywords=["央厨","生鲜"]` 与旧字段 `room_keyword="门店"` 的规则
- **THEN** 存储结果为去重后的 `room_keywords=["央厨","生鲜","门店"]`，且不再携带 `room_keyword` 字段

### Requirement: 范围命中判定

规则对某群的命中 SHALL 为：关键词命中（群名包含 `room_keywords` 中任一关键词）**∪** 负责人命中（该群绑定负责人集合包含 `owner_wx_ids` 中任一负责人）。`room_keywords` 与 `owner_wx_ids` 均缺省或为空 SHALL 命中全部群。普通规则（分档）与值班规则 SHALL 采用同一命中口径。

#### Scenario: 多关键词任一包含即命中

- **WHEN** 规则 `room_keywords=["央厨","生鲜"]`，扫描群名为「央厨-1号群」「生鲜直营群」「门店售后期群」
- **THEN** 前两群命中本规则，第三群不命中

#### Scenario: 负责人名下群全部命中

- **WHEN** 规则 `owner_wx_ids=["张三"]`，张三绑定负责「门店售后期群」与「物流协调群」（群名不含任何关键词）
- **THEN** 两群均命中本规则，张三未绑定的群不因负责人命中

#### Scenario: 关键词与负责人取并集

- **WHEN** 规则 `room_keywords=["央厨"]` 且 `owner_wx_ids=["李四"]`
- **THEN** 群名含「央厨」的群命中，李四绑定但群名不含「央厨」的群也命中，其余群不命中

#### Scenario: 两者均空命中全部群

- **WHEN** 规则未配置任何范围字段
- **THEN** 所有群均命中本规则（与既有"留空=全部群"语义一致）

#### Scenario: 未绑定群不因负责人命中

- **WHEN** 值班规则仅配置 `owner_wx_ids=["张三"]`，某群无任何绑定负责人
- **THEN** 该群不命中本规则；若该群群名命中关键词仍可命中

### Requirement: 范围字段保存校验

保存规则集时 SHALL 校验：`owner_wx_ids` 全部账号在职（与负责人/通知对象同口径），存在离职或不存在账号时整体拒绝；`room_keywords` 条目 SHALL 为 strip 后非空的字符串，非法时整体拒绝。

#### Scenario: 离职负责人被整体拒绝

- **WHEN** 保存的规则 `owner_wx_ids` 包含离职账号
- **THEN** 保存接口返回业务错误并指出非法账号，原配置不变

#### Scenario: 非法关键词条目被整体拒绝

- **WHEN** 保存的规则 `room_keywords` 含空字符串或非字符串条目
- **THEN** 保存接口返回业务错误，原配置不变
