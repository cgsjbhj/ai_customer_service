# Tasks

## 1. 控制中心抽屉加宽可拖拽（反馈 1）

- [x] 1.1 `frontend/src/views/console/ConsoleView.vue` 绑定推断规则抽屉（:365，现 560px）与分档规则抽屉（:409，现 600px）加 NDrawer 原生 `resizable` + `min-width=480` + `max-width=min(1280, window.innerWidth*0.9)`，默认宽分别 720/760px。验证：`cd frontend && npx vitest run` 通过；本地起前端打开两抽屉，默认宽度下规则行控件不换行、拖拽边缘宽度实时变化且不越界
- [x] 1.2 `frontend/src/components/common/RoomBindingsDrawer.vue`（:149，现 420px）顺带加 `resizable` + min/max（默认宽不变）。验证：同 1.1 手动拖拽检查

## 2. 时长展示分钟粒度——三端对齐（反馈 5 展示侧）

统一规则：null→「未回复」；<60s→「<1分钟」；`total=ceil(s/60)`，`h,m=divmod(total,60)`，h≥1→「X时Y分」否则「X分钟」。

- [x] 2.1 重写 `frontend/src/views/chat-analysis/format.ts` 的 `formatDuration`（现 :14-20），同步更新/新增其 vitest 用例：45s→「<1分钟」、975s→「17分钟」、3700s→「1时2分」、null→「未回复」。验证：`cd frontend && npx vitest run` 相关用例通过
- [x] 2.2 重写 `backend/app/services/chat_report_share_html.py` `_fmt_duration`（:470-485）为同规则，更新对应 pytest 断言（分享页渲染超时清单/员工表/KPI 的时长文本）。验证：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -k share -x`（按实际测试文件名调整）通过
- [x] 2.3 重写 `backend/app/services/chat_analysis_export.py` `_format_duration`（:172-180）为同规则；「平均等待(秒)」表头（:242 等）改「平均等待(分钟)」、数值 `ceil(avg_reply_seconds/60)`。验证：`pytest` 导出相关用例（断言 975s→「17分钟」）通过
- [x] 2.4 `backend/app/services/reply_timeout_remind.py` 提醒文案分钟数统一为 ceil（:59-61、:155-158、:316-319），更新对应 pytest。验证：`pytest` reply_timeout 相关用例通过
- [x] 2.5 `frontend/src/views/timeout-records/TimeoutRecordsView.vue:43` `Math.round(x/60)` 改 `Math.ceil`。验证：vitest 通过

## 3. 阈值分钟录入（反馈 5 配置侧）

- [x] 3.1 `ConsoleView.vue` 全局阈值（:267-274）与分档规则行阈值（:420）改分钟输入：min=1/max=60/step=1/精度 0，label「超时阈值（分钟）」；读取 `Math.round(threshold_seconds/60)` 展示、保存 ×60 提交；新增规则默认 5 分钟；:275 说明文案同步。验证：vitest 通过 + 手动：存储 900 秒时显示 15，改 5 保存后接口收到 300，重开仍显示 5
- [x] 3.2 后端 `system_config_service.py` 校验报错文案（:185-195「60-3600 的整数（秒）」等）、`schemas/system-config.py` 字段描述（:31,38）、`endpoints/system_configs.py` docstring（:50）改分钟口径表述（校验逻辑仍为秒 60–3600，不变）。验证：`pytest` system_config 相关用例通过

## 4. 群名关键词提示与候选（反馈 4）

- [x] 4.1 `ConsoleView.vue` 分档规则抽屉：说明文案（:412-415）与关键词 placeholder（:421）补匹配语义（群名包含才命中、留空=全部群、示例「央厨」）；`n-input` 换 `n-auto-complete`（允许自由输入），抽屉打开时经 `api/modules/room.ts` 拉群名列表做候选（客户端子串过滤）。验证：vitest 通过 + 手动：输入「央厨」出现含该子串的群名候选

## 5. 分享页 CSV 导出全量（反馈 2）

- [x] 5.1 `backend/app/services/chat_report_share_html.py` `_JS_TEMPLATE` 中 `sectionCsv`（:394 附近）移除对 `pg-hidden` 的过滤、仅保留 `hidden`；补 pytest 字符串断言（模板中该过滤条件只剩 `hidden`）。验证：`pytest` share html 相关用例通过 + 手动：对含 180 条超时会话的报告生成分享页，超时栏目翻到第 1 页点「导出」，CSV 为 180 行数据；「导出全部」同样全量

## 6. 手动推送接收人统一（反馈 3）

- [x] 6.1 `backend/app/services/chat_report_share_service.py` `send_share_push`（:335-363）发送环节由 `send_markdown_to_configured` 改为调用 `report_push_service.push_report_markdown`（接收人读 system_configs `report_push.receivers`，回落 env），消息内容与"推送失败不影响链接签发"语义不变。验证：新增/更新 pytest——配置 receivers=[A,B] 时 mock 收到 to_user=[A,B]；未配置时回落 env 接收人；推送异常时 `create_or_reuse` 仍返回链接

## 7. 集成验证与回归

- [x] 7.1 后端格式化与全量回归：`ruff format` 后 `cd backend && .venv/Scripts/python.exe -m pytest`，读取输出汇总行确认全绿（勿以管道尾 exit code 判定）
- [x] 7.2 前端全量：`cd frontend && npx vitest run` 全绿
- [x] 7.3 手动过场景（dev 起前后端 + 消费者）：两抽屉拖拽、阈值分钟保存回显、关键词候选、分享页导出全量、手动推送接收人为控制中心配置；输出测试报告并提示用户归档

## Workflow follow-up

- 全部任务完成后运行 `/opsx:archive` 归档（归档前由用户确认）。
- git 提交/push 由用户执行（AI 只读 git）。
