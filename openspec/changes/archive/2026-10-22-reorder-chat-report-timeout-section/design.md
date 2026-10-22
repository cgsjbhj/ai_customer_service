## Context

报告模块顺序在两处以「镜像」方式定义，必须同步修改、保持一致：

- 前端系统页：`frontend/src/views/chat-analysis/ChatAnalysisView.vue` 的 `n-collapse-item` 模板区块顺序 + 标题编号（一~九写死在标题文本里）。
- 后端分享页：`backend/app/services/chat_report_share_html.py` 的 `_SECTION_RENDERERS` 注册表（(模块键, 区块标题, 渲染函数) 三元组列表），分享 HTML 按注册表顺序渲染。

分享 HTML 的复用机制：`chat_report_share_service.py` 在 Redis 缓存命中且 `render_version` 与当前 `_RENDER_VERSION` 一致时直接复用既有 COS 静态页；渲染逻辑变更（含模块顺序变更）需递增 `_RENDER_VERSION` 触发旧链接失效重渲染（见 `chat-report-share` 规格）。

前端模块懒加载、展开状态（`MODULE_KEYS` / `expandedNames` / `onExpand`）全部按模块 name 键控，与区块 DOM 顺序无耦合。

## Goals / Non-Goals

**Goals:**

- 前后端两处模块顺序与编号一次性对齐：overview → staff → group_reply → timeout → 其余不变。
- 已签发的旧分享链接在部署后自动失效重渲染，展示新顺序。

**Non-Goals:**

- 不改动任何模块的内容渲染、数据聚合与 API 契约。
- 不调整「默认仅展开第一个区块」策略（一览图仍为首个展开区块；一览图为空时首个非空模块展开——重排后该角色自然变为员工时效分布）。
- 不回收/清理既有 `staff-timeliness-reporting` 规格中已存在但实现此前未对齐的「员工时效居第二板块」要求（本次变更正是向其对齐）。

## Decisions

1. **后端只动注册表顺序与标题文本，不动 `_section_*` 渲染函数本体。** 渲染函数与模块数据无位置概念，仅 `_SECTION_RENDERERS` 列表顺序与标题编号决定展示顺序；同时更新各 `_section_*` 文档字符串里「与页面模块N对齐」的编号引用，避免注释失真。备选方案（给注册表加 sort 权重字段）引入无必要的间接层，否决。
2. **`_RENDER_VERSION` 2→3。** 模块顺序属于渲染输出变更，旧缓存静态页与新页面观感脱节，符合既有「渲染逻辑变更时递增」约定；复用/失效链路（Redis 双向键、引用计数递减、COS 物理清理）已有实现与单测覆盖，无需新代码。
3. **前端直接移动模板区块并改标题文本。** 折叠区块间无共享局部状态；编号写在标题字符串中（`二、超时会话清单（按超时阈值）` 等），随移动同步改号即可。备选方案（编号由 `v-for` 索引生成）会改掉全部九个标题的书写方式，超范围，否决。
4. **测试同步策略。** 后端 `test_chat_report_share_html.py` 的 `_SECTION_TITLES` 顺序表同步重排，`test_first_non_empty_section_is_the_expanded_one` 的断言对象由超时会话清单改为员工时效分布，并新增「标题按新顺序出现」的顺序断言（`doc.index` 递增）钉住回归。前端现有单测按模块 name 断言、与顺序无关，预期不需改动；跑全量 vitest 验证。

## Risks / Trade-offs

- [旧分享链接在版本比对时触发失效+重渲染，首次访问略慢] → 一次性成本，链路已有兜底（失效失败由过期清理任务兜底），可接受。
- [两处顺序将来仍可能被单端修改而漂移] → 后端注册表注释已声明「顺序与页面九大模块一致」，本次再以顺序断言单测钉住后端侧；前端侧改动在本次 tasks 中与后端同批完成。
- [文档字符串/注释中的模块编号引用遗漏] → 以「模块二/三/四」关键字全局检索核对。

## Migration Plan

后端先合入（含 `_RENDER_VERSION` 递增），前端随后合入；两者之间存在短暂窗口期时，分享页（后端渲染）已按新顺序展示，系统页仍为旧顺序——仅编号观感差异，无功能影响。回滚即还原两文件提交，`_RENDER_VERSION` 回退后旧缓存已失效的链接会按回滚版渲染器重新签发，无数据风险。
