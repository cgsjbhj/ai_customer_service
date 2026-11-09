# Proposal

## Why

生产实证（2026-11-09，`backend/scripts/diag_minutes_missing_20261109.py`）：实施组已建、消息正常发送，但存在标记形态超出识别口径的纪要被漏抓——汪洋连发 `##回访纪要##`（无【】括号）全部漏抓，张嘟 11-04 的 `【##实施纪要# #】`（## 误敲为 `# #`）漏抓。业务确认标准口径就是 `#实施纪要#` / `#回访纪要#`，括号与双 # 只是习惯变体，识别应放宽。

## What Changes

- 纪要标记识别口径放宽：标准标记 = 行首 `#实施纪要#` / `#回访纪要#`；`#` 与 `##` 两侧各自合法（可混用）、外层【】括号可省略、容忍 `##` 误敲为 `# #`（# 与 # 间空白）。
- 现有已识别形态（`【##实施纪要##】` 等）保持全部命中，无回归。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `report-minutes`: 「纪要来源与识别口径」需求的标记定义变更——由「以【##实施纪要##】/【##回访纪要##】开头（宽容【#xx纪要#】等 #/## 变体）」改为「以 `#实施纪要#`/`#回访纪要#` 开头（#、## 各侧自选，【】括号可省略，容忍 `# #` 空格变体），标记必须在行首」。

## Impact

- `backend/app/services/minutes_parser.py`：`_MARKER_RE` 正则放宽（`detect_minutes` 行为变化，`split_sections` 不动）。
- `backend/tests/unit/test_minutes_parser.py`、`test_minutes_source.py`：补无括号/空格变体用例。
- 已上线报告的存量数据不受影响；放宽后历史漏抓条目随报告重生成自然补入。
