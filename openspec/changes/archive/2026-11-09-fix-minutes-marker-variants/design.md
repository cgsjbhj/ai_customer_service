# Design

## Context

仅放宽 `minutes_parser._MARKER_RE` 一个正则；`detect_minutes` 其余逻辑（NFKC 归一、strip、行首匹配、剥离标记取正文）与 `split_sections` 不动。上游 `minutes_source.collect_wecom_group_minutes` 无需改动。

## Goals / Non-Goals

- Goals：`#`/`##` 各侧自选、【】括号可省略、容忍 `# #` 空格变体；旧命中集零回归（严格超集）。
- Non-Goals：不做 `# 实施纪要 #`（# 与词之间空白）等更激进的模糊匹配；不改分节解析、归属、点评、渲染。

## Real-World Behavior

新标记匹配形态（NFKC+strip 后行首，`W⊂{实施纪要,回访纪要}`，S = `#` | `##` | `# #`）：

```
^【? S W S 】?
```

生产实证待补抓样本（2026-11-04~11-08，`backend/scripts/diag_minutes_missing_20261109.py` 可复跑验证）：
- `##回访纪要##\n一、基本信息…`（汪洋，无括号）
- `【##实施纪要# #】\n基本信息…`（张嘟，# 间空白）

## Migration Plan

无存量迁移：识别发生在报告生成时，历史漏抓随 `run_chat_analysis_report.py --clear` 重生成自然补入；部署后次日 03:00 日报自动按新口径识别。

## Open Questions

（无——口径由业务拍板：标准标记即 `#实施纪要#` / `#回访纪要#`。）
