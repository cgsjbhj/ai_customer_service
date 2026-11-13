# Tasks

## 1. 服务端组块渲染

- [x] 1.1 `_section_minutes` 改为按组分块：每组渲染 `<details class="min-group" open>`（仅首组 open），组头 `<summary>` 含组名 + 组内统计（提交人数 / 实施条数 / 回访条数 / 未提交人数，未提交取自 stats.zero_submission_members 按组过滤），组内 `.minutes-cards` 网格装该组卡片；卡片增加 `data-type="impl|visit"` 维度属性。验证：`test_chat_report_share_html.py::TestMinutesSection` 断言组块结构与首组 open 标记通过
- [x] 1.2 `_CSS` 增加组块样式（summary 组头行、统计徽标、去 marker、折叠动效），移动端单列保持。验证：单测断言样式类存在 + 手工核对生成的 HTML
- [x] 1.3 纪要栏目渲染 `_toolbar_html`（类型 chips：全部/实施纪要/回访纪要 + 关键字搜索 + 计数）。验证：单测断言 `data-dim="type"` chips 与搜索框标记存在

## 2. 筛选控制器扩展

- [x] 2.1 `_JS_TEMPLATE` 的 `makeCtrl` 行选择器扩展覆盖 `.min-card`（卡片匹配复用 data-* 维度 + 文本搜索）；`.min-group` 组块联动：无可见卡片整块隐藏（类比 group-row）。验证：单测断言 JS 含卡片选择器与组块联动逻辑
- [x] 2.2 筛选生效时命中组块自动 `open=true`，清空筛选恢复仅首组展开。验证：单测断言 JS 含展开/恢复分支

## 3. 版本与回归

- [x] 3.1 `_RENDER_VERSION` 9→10（注释说明 v10 变更点）。验证：`test_chat_report_share_service.py` 既有版本断言适配通过
- [ ] 3.2 全量后端测试通过（`cd backend && .venv/Scripts/python.exe -m pytest tests/unit/test_chat_report_share_html.py tests/unit/test_chat_report_share_service.py -v` 后跑全量），既有其他栏目筛选/导出断言无回归

## Workflow follow-up

- 平台页（frontend `MinutesSection.vue`）同等分组折叠 + 筛选改造：独立变更跟进（代码隔离红线）
- 归档顺序注意：本 change 的 `report-minutes` delta 与在途 `reply-timeout-reminder` 无 requirement 重叠，归档不受阻塞；仍按惯例先检查在途 change 重叠
