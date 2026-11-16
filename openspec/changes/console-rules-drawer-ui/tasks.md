# Tasks

## 1. 绑定推断规则抽屉重构

- [ ] 1.1 新建 `frontend/src/components/console/BindingRulesDrawer.vue`：迁入绑定规则抽屉模板与逻辑（props: show/staffOptions；emit: update:show），ConsoleView 改为引用子组件
- [ ] 1.2 规则行弃用 NDynamicInput，改 `v-for` 自绘卡片行（类型下拉/模式输入/负责人多选/唯一删除按钮），grid 配比 `minmax(96px,auto) minmax(140px,1fr) minmax(240px,2.2fr) auto`
- [ ] 1.3 顶部长说明文案瘦身：一句主旨 + 三种规则类型语义改为类型下拉 option 副文本/行内提示
- [ ] 1.4 移除旧的 `addRule`/NDynamicInput 相关死代码与 `.rule-row` 旧样式

## 2. 超时规则抽屉生效时段重构

- [ ] 2.1 新建 `frontend/src/components/console/TimeoutRulesDrawer.vue`：迁入超时规则抽屉模板与逻辑，ConsoleView 改为引用
- [ ] 2.2 生效时段行拆为两组：星期组（复选标签缩短为一~日 + title 全称 + 工作日/周末/每天预设）与起止时间组（含跨天标签），组间竖分隔线，组内 nowrap、组间整组换行
- [ ] 2.3 规则卡片三行分组对齐统一（标题行/人员阈值关键词行/时段行），顶部说明文案按 D4 瘦身
- [ ] 2.4 白名单行沿用现有 grid，随抽屉拉伸

## 3. 测试与验证

- [ ] 3.1 vitest 单测：BindingRulesDrawer 挂载渲染规则行、增删行、保存 payload 结构不变（rules 数组契约与现 API 一致）
- [ ] 3.2 vitest 单测：TimeoutRulesDrawer 生效时段分组渲染、星期预设切换写入 weekdays、跨零点标签显隐、值班规则必填校验
- [ ] 3.3 手动验证（Playwright 脚本或 dev server）：默认 720/760px 宽两抽屉无折行错位；拖宽后行跟随拉伸；拖窄时组整组换行
- [ ] 3.4 全量回归：`cd frontend && npx vitest run` 通过；`yarn lint` + `yarn type-check` 通过

## Workflow follow-up

- 归档前由用户按流程执行 E2E 场景验收，全绿后 `/opsx:archive`
