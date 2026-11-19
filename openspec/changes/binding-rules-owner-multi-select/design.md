# Design

## Context

见 proposal.md。现状约束：规则集存于 `system_configs` 表 JSON key `reply_timeout.rules`（整体替换式保存）；引擎为纯函数模块 `app/services/reply_timeout_rules.py`（`resolve_tiers` 已接收群绑定负责人 `bound_staff`，`resolve_duty` 只收 `room_name`）；调用点唯一——`reply_timeout_remind.py` 扫描循环（每回合已拿到 `resolve_responders` 的绑定负责人列表）。前端抽屉在 `ConsoleView.vue`，群名候选与在职员工选项（`staffOptions`）均已就绪。

## Goals / Non-Goals

**Goals:**

- 规则范围 = 群名关键词多选 ∪ 群负责人多选（负责人绑定的群全部命中）
- 存量单关键词规则免迁移、读取兼容；保存自动归一为新格式
- 普通/值班规则同口径；保存校验在职账号，非法整体拒绝

**Non-Goals:**

- 不给结束语白名单词条增加群范围绑定（用户诉求仅针对规则的绑定范围）
- 不做规则存储结构迁移（无 DDL、无数据回填脚本）
- 不改 Redis 回合状态 / Lua 脚本（命中判定全在 Python 侧）

## Decisions

### D1: 命中语义取并集（OR）

`scope_hit = 群名包含任一关键词 OR 群绑定负责人 ∈ owner_wx_ids`；两者均空 = 全部群。
**理由**：需求原话"负责人负责的群都包含在范围里"是扩张语义；交集（AND）会把选负责人的效果收窄到"还得命中关键词"，与诉求矛盾。
**备选**：AND 语义可表达"央厨群里李四负责的"这类细粒度——未要求，若将来需要再加独立开关，不引入两套语义。

### D2: 并列新字段 + 读取兼容 + 保存归一，不做数据迁移

- 新字段：`room_keywords: string[]`、`owner_wx_ids: string[]`；旧字段 `room_keyword` 仅读兼容（缺 `room_keywords` 时按 `[room_keyword]` 解析）。
- `save_timeout_rules` 归一：合并新旧关键词 → strip → 去空 → 保序去重 → 写 `room_keywords`，同时回写 `room_keyword = room_keywords[0]`（非空时）。
**理由**：免 DDL/回填；回写 legacy 首关键词让旧版本引擎/前端回滚后仍按首关键词近似命中，而非把规则放大成"全部群"（该系统对误提醒敏感）。
**备选**：存量迁移脚本一次性改 JSON——收益仅省去读兼容分支，成本是发布耦合，放弃。

### D3: 引擎以纯函数收敛命中，`resolve_duty` 增加绑定负责人参数

- `reply_timeout_rules.py` 新增私有函数 `_scope_hit(rule, room_name, bound_staff)`，`resolve_tiers` / `resolve_duty` 共用（删除两处内联的 `kw in room_name` 判断）。
- `resolve_duty(room_name, rules, now)` → `resolve_duty(room_name, bound_staff, rules, now)`；唯一调用点 `reply_timeout_remind.py` 已在作用域内持有 `bound`，直接传参。
**理由**：调用点已有绑定数据，负责人命中零额外查询；纯函数保持单测友好（现有 `test_reply_timeout_rules.py` 直接覆盖）。
**备选**：在 remind 层预查"负责人 → roomid 集合"再过滤回合——多一次反向查询且复用性差，放弃。

### D4: 校验复用既有在职校验，归一在后端兜底

- `owner_wx_ids` 并入 `all_wx` 走 `map_active_by_wx_user_ids` 一次性在职校验（普通/值班规则均适用）；`room_keywords` 条目要求 strip 后非空字符串，非法整体拒绝。
- 前端多选控件天然不产生空标签，不做重复前端校验。
**理由**：与 `staff_wx_ids`/`notify_wx_ids` 同一口径，无新错误分支。

### D5: 前端控件用 Naive UI 原生多选

- 群名关键词：`n-select` `multiple + filterable + tag`，options = 群名列表（可搜候选，也可回车保留自由输入的关键词标签）。
- 群负责人：`n-select` `multiple + filterable`，复用 `staffOptions`。
- 布局：范围绑定独立成行（关键词 + 负责人两个多选拉伸），与人员/阈值行分离，避免第二行挤压。
- `loadTr` 读入时归一：`room_keywords = [...(r.room_keywords ?? (r.room_keyword ? [r.room_keyword] : []))]`，集合字段独立拷贝（沿用既有防串引用模式）。
**理由**：`tag` 模式是 Naive UI 对"候选 + 自由输入多选"的原生能力；自组 `n-dynamic-tags + n-auto-complete` 属重复造轮子（前端规范禁止）。

## Risks / Trade-offs

- [回滚后 owner 范围失效] 归一回写首关键词兜底关键词场景；owner 圈群在旧引擎下退化为仅首关键词命中（范围收窄、少提醒，可接受方向）。→ 上线后避免快速回滚；如需回滚先导出规则 JSON 留档。
- [旧前端编辑新数据丢字段] 旧 UI 只认 `room_keyword` 单值，整体替换保存会丢 `owner_wx_ids` 与其余关键词。→ 前后端同版本发布；该风险与既有整体替换语义一致，不做双写。
- [`resolve_duty` 签名变更漏改调用方] 全局仅 `reply_timeout_remind.py` 与单测两处。→ 实现时全局检索 `resolve_duty` 确认。
- [未绑定群 + 仅负责人范围 = 永不命中] 扫描对无绑定群本就跳过分档（`resolution is None → continue`），值班规则按 spec 明示"负责人命中依赖绑定关系"。→ 抽屉说明文案写清。

## Migration Plan

1. 后端先行合入（读兼容旧数据，新字段未写入前行为不变）；前端随后。
2. 无部署顺序强依赖：新前端保存 → 旧数据自动归一；纯后端部署也可独立回滚。
3. 归一在首次保存后发生，`system_configs` 无需手工干预。
