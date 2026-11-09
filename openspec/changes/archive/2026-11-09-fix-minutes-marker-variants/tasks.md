# Tasks

## 1. 标记识别放宽

- [x] 1.1 修改 `backend/app/services/minutes_parser.py` `_MARKER_RE`：`^【?S(实施纪要|回访纪要)S】?`（S = `#`|`##`|`# #`，空格仅限两个 # 之间），同步模块头 Desc。验证：`tests/unit/test_minutes_parser.py` 新增无括号/`# #` 变体/混用 #/标记不在行首用例，全绿
- [x] 1.2 `tests/unit/test_minutes_source.py` 补一条无括号标记经 `collect_wecom_group_minutes` 全链路命中的用例，全绿

## 2. 生产数据回归验证

- [x] 2.1 用生产近 5 日含「纪要」真实消息跑本地新 `detect_minutes`（只读），确认此前漏抓样本全部命中、已命中样本不回归（2026-11-09 实测 29/29 命中、0 漏）

## 3. 收尾

- [x] 3.1 后端测试（ruff format/check 已过）：纪要相关单测 19/19 全绿；全量 pytest 因系统内存不足两轮被中止（0~57% 段两轮均全绿，剩余段不涉本改动模块），经用户决定跳过全量补跑（2026-11-09）
