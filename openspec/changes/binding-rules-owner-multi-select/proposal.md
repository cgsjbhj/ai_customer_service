# Proposal

## Why

超时分档规则与结束语白名单抽屉中，规则的群范围绑定目前仅支持**单个**群名关键词（群名包含匹配）。实际运营按人管群——负责人绑定关系（room-binding）已存在——"选某负责人即圈定其名下全部群"是更自然的配置方式；同时单个关键词无法表达"央厨 + 生鲜两类群"这类多群集合，需要多选。

## What Changes

- 规则（普通 + 值班）新增两个可选范围字段：
  - `room_keywords: string[]` —— 群名关键词**多选**，群名包含任一关键词即命中；
  - `owner_wx_ids: string[]` —— 群负责人**多选**，所选负责人绑定的群全部命中。
- 命中语义：范围 = 关键词命中 **∪** 负责人命中；两者均留空 = 全部群（与现状一致）。
- 旧单值字段 `room_keyword` 保留**读取兼容**（存量规则按 `[room_keyword]` 解析）；保存时归一为 `room_keywords` 写回。
- 保存校验：`owner_wx_ids` 必须在职（与负责人/通知对象同口径，非法整体拒绝）；关键词去空、去重。
- 引擎侧 `resolve_tiers` / `resolve_duty` 按"关键词 ∪ 负责人"判定命中；`resolve_duty` 增加**群绑定负责人列表**参数（负责人命中依赖绑定关系）。
- 控制台抽屉 UI：群名关键词改为多选输入（群名候选可搜、可自由输入标签），新增群负责人多选（复用在职员工选项）。
- 无破坏性变更：接口路径与既有字段语义不变，旧客户端提交的 `room_keyword` 仍被接受。

## Capabilities

### New Capabilities

- `reply-timeout-rules`: 超时规则的范围绑定契约与命中判定——规则存储字段（room_keywords/owner_wx_ids 及旧格式兼容）、保存校验（在职/去重）、"关键词 ∪ 负责人"命中语义。

### Modified Capabilities

- `console-rules-config`: 规则抽屉的范围绑定控件从单关键词输入升级为"群名关键词多选 + 群负责人多选"，说明文案与候选行为同步更新。

## Impact

- **backend**
  - `app/services/reply_timeout_rules.py` —— 命中判定（新增范围命中函数，`resolve_tiers`/`resolve_duty` 接入；`resolve_duty` 签名变更）
  - `app/services/system_config_service.py` —— `save_timeout_rules` 校验与旧格式归一
  - `app/services/reply_timeout_remind.py` —— `resolve_duty` 调用处传入群绑定负责人
- **frontend**
  - `src/api/modules/reply-timeout.ts` —— `TimeoutRule` 类型扩展
  - `src/views/console/ConsoleView.vue` —— 规则卡片的范围绑定控件
- **tests** —— `tests/unit/test_reply_timeout_rules.py`、`tests/unit/test_system_config_service.py` 扩展；前端 vitest 补充
- **数据** —— `system_configs` 表 `reply_timeout.rules` JSON 存量旧格式免迁移（读取兼容），下次保存自动归一
