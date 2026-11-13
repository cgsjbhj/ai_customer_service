# Proposal

## Why

纪要栏目卡片流当前把所有实施组的成员条目全量平铺在一个网格里（`_section_minutes` 直接 flatten groups→members→items）：组一多页面冗长、没有组维度浏览结构、也无法按类型（实施/回访）聚焦，信息密度低。报告接收人核对纪要的自然单位是实施组，需要"按组折叠浏览 + 条件筛选"的形态。

## What Changes

- 分享页纪要卡片流改为**按实施组分块**：每组一个可折叠组块，组头展示组名与组内统计（提交人数 / 实施条数 / 回访条数 / 未提交人数）；**默认仅第一个组展开，其余折叠**。
- 新增栏目内筛选工具条：**类型 chips（全部 / 实施纪要 / 回访纪要）+ 关键字搜索**（匹配姓名 / 基本信息要点 / 原文 / 点评文本）+ 筛选结果计数。
- 筛选联动：无命中卡片的组块（含组头）整体隐藏；筛选生效时命中组自动展开，清空筛选恢复默认折叠态（仅首组展开）。
- 栏目级指标卡与蓝底提交情况汇总条保持不变（总览口径）。
- 分享页渲染版本号 `_RENDER_VERSION` 9→10，旧有效链接下次访问按既有规则失效并重渲染为新版布局。
- 平台页（frontend `MinutesSection.vue`）的同等改造**不在本变更范围**（代码隔离红线：本变更仅改后端），作为后续独立变更跟进。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `report-minutes`: 新增 requirement「分享页组块折叠浏览」——卡片流按实施组分块、组头统计、默认首组展开其余折叠（原「栏目展示」requirement 的指标卡+汇总条+卡片流口径不变，每条一卡的卡片内容不变）。
- `chat-report-section-filters`: 新增 requirement「纪要栏目客户端筛选（分享页先行）」——类型 chips + 关键字搜索 + 计数 + 空组隐藏 + 筛选展开/清空恢复联动。

## Impact

- `backend/app/services/chat_report_share_html.py`：`_section_minutes` 分组分块渲染（组头统计、`details` 折叠）、`_JS_TEMPLATE` 通用筛选控制器扩展卡片筛选（或纪要专用控制器）、`_CSS` 组块样式。
- `backend/app/services/chat_report_share_service.py`：`_RENDER_VERSION` 9→10。
- `backend/tests/unit/test_chat_report_share_html.py`：`TestMinutesSection` 既有断言适配（组块结构）+ 新增分组折叠/筛选标记断言。
- 不涉及 API、`minutes_json` 数据契约、导出 xlsx 口径变更；平台页（frontend）不动。
