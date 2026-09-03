#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_report_share_html.py
# @Author: 万思磊
# @Date: 2026/8/26
# @Desc: 聊天分析报告分享页渲染 — 从报告结构化数据生成单文件自包含 HTML（内联 CSS + 原生 JS 折叠交互），
#        按前端 ChatAnalysisView 九大模块复刻页面观感；所有数据插值经 HTML 转义防存储型 XSS。
#        纯渲染模块：不触 DB/Redis/COS，context 由 chat_report_share_service 组装。

import html
from datetime import datetime
from typing import Any, Dict, List, Optional

# ── 样式配色说明（与前端页面配色对齐，页面改版时在下文 _CSS 内单点同步） ──────────
# 主色 #2d8cf0（区块标题竖条，ChatAnalysisView .sub-title/.track-title）
# 页面背景 #f5f7f9（layout-content 同色）/ 主文字 #1f2937 / 次要文字 #6b7280

# 一览图 KPI 回复时长分桶（与前端 OVERVIEW_BUCKET_DEFS 对齐）
_OVERVIEW_BUCKETS: List[Dict[str, str]] = [
    {"key": "under_1", "label": "<1分钟"},
    {"key": "1_5", "label": "1-5分钟"},
    {"key": "5_15", "label": "5-15分钟"},
    {"key": "15_30", "label": "15-30分钟"},
    {"key": "over_30", "label": ">30分钟"},
    {"key": "unanswered", "label": "未回复"},
]
# 绑定员工回复时间细分列（与前端 REPLY_BUCKET_COLS 对齐）
_REPLY_BUCKETS: List[Dict[str, str]] = [
    {"key": "under_5", "label": "0-5分"},
    {"key": "5_10", "label": "5-10分"},
    {"key": "10_15", "label": "10-15分"},
    {"key": "15_30", "label": "15-30分"},
    {"key": "over_30", "label": "30分+"},
]
# 行为数据发言时段标签（与前端 slotLabels 对齐）
_BEHAVIOR_SLOT_LABELS: Dict[str, str] = {
    "morning": "上午(6-12)",
    "afternoon": "下午(12-18)",
    "evening": "晚间(18-24)",
    "night": "夜间(0-6)",
}
# 诉求分类标签 + 配色（与前端 demandCatLabels/demandCatType 对齐）
_DEMAND_CATS: Dict[str, Dict[str, str]] = {
    "consultation": {"label": "咨询", "kind": "info"},
    "feedback": {"label": "反馈", "kind": "warning"},
    "complaint": {"label": "投诉", "kind": "error"},
    "suggestion": {"label": "建议", "kind": "success"},
    "order": {"label": "成交", "kind": "success"},
    "irrelevant": {"label": "无关", "kind": "default"},
}
# 产品/活动问题类别标签（与前端 productKindLabels 对齐）
_PRODUCT_KINDS: Dict[str, str] = {
    "product_pain": "产品痛点",
    "activity_bug": "活动bug",
    "copy_ambiguity": "文案歧义",
    "feature_gap": "功能缺失",
}
# 服务效果问题类别标签（与前端 serviceCatLabels 对齐）
_SERVICE_CATS: Dict[str, str] = {
    "unresolved": "未解决",
    "repeat_question": "重复追问",
    "vague_answer": "回答含糊",
    "shirk": "推诿",
    "knowledge_gap": "知识盲区",
    "slow_handling": "处理慢",
}
# 产品问题严重度配色（与前端 severityType 对齐）
_SEVERITY_KINDS: Dict[str, str] = {
    "low": "success",
    "medium": "warning",
    "high": "error",
}
# 指标说明（P50/P90，页面为 hover 提示，静态页以 title 属性承载）
_P50_TIP = "P50（中位数）：50% 的会话等待时间不超过该值，反映典型等待水平"
_P90_TIP = "P90：90% 的会话等待时间不超过该值，反映最差 10% 客户的长尾等待体验"
_REPLY_BUCKET_TIP = "该员工本时段已回复回合按等待时长细分：0-5 / 5-10 / 10-15 / 15-30 / 30 分钟以上，值为次数"

# 页面样式（纯字符串常量，配色与前端页面一致，页面改版时在此单点同步）
_CSS = """* { box-sizing: border-box; }
body { margin: 0; background: #f5f7f9; color: #1f2937;
  font: 14px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB",
  "Microsoft YaHei", sans-serif; }
.report { max-width: 900px; margin: 0 auto; padding: 12px; }
/* 头部卡片（对应页面筛选卡） */
.page-head { background: #fff; border-radius: 4px; padding: 14px 20px; margin-bottom: 16px;
  box-shadow: 0 1px 2px rgba(0,0,0,.04); }
.page-title { font-size: 18px; font-weight: 600; }
.page-meta { margin-top: 6px; font-size: 13px; color: #6b7280; }
.page-meta .sep { margin: 0 8px; }
/* 折叠区块（对应 n-collapse） */
.sec { background: #fff; border-radius: 4px; margin-bottom: 12px; box-shadow: 0 1px 2px rgba(0,0,0,.04);
  overflow: hidden; }
.sec-head { display: flex; align-items: center; padding: 12px 16px; cursor: pointer; user-select: none; }
.sec-arrow { width: 0; height: 0; margin-right: 8px; transition: transform .2s;
  border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #2d8cf0; }
.sec.closed .sec-arrow { transform: rotate(-90deg); }
.sec-title { font-size: 15px; font-weight: 600; }
.sec.closed .sec-body { display: none; }
.sec-body { padding: 4px 16px 16px; }
/* 统计卡（对应 n-statistic 网格） */
.stat-grid { display: grid; gap: 14px 12px; margin: 8px 0 4px; }
.cols-4 { grid-template-columns: repeat(4, 1fr); }
.cols-5 { grid-template-columns: repeat(5, 1fr); }
@media (max-width: 640px) { .cols-4, .cols-5 { grid-template-columns: repeat(2, 1fr); } }
.stat-label { font-size: 12px; color: #6b7280; }
.stat-value { font-size: 22px; font-weight: 600; line-height: 1.4; word-break: break-all; }
.stat-label .help { cursor: help; border-bottom: 1px dashed currentColor; }
/* 表格（对应 n-data-table size=small） */
.tbl-wrap { overflow-x: auto; margin: 8px 0 4px; -webkit-overflow-scrolling: touch; }
.tbl { border-collapse: collapse; width: 100%; font-size: 13px; }
.tbl th, .tbl td { padding: 6px 10px; text-align: left; white-space: nowrap; border-bottom: 1px solid #efeff2; }
.tbl th { background: #fafafc; font-weight: 500; color: #52525b; }
.tbl tbody tr:last-child td { border-bottom: none; }
.tbl td.wrap { white-space: normal; min-width: 160px; }
/* 标签（对应 n-tag round size=small） */
.tag { display: inline-block; padding: 1px 9px; border-radius: 999px; font-size: 12px; line-height: 1.7;
  background: #f4f4f5; color: #909399; }
.tag-info { background: rgba(45,140,240,.1); color: #2d8cf0; }
.tag-success { background: rgba(24,160,88,.1); color: #18a058; }
.tag-warning { background: rgba(240,160,32,.12); color: #f0a020; }
.tag-error { background: rgba(208,48,80,.1); color: #d03050; }
/* 小节标题（对应 .track-title / .dept-title / .sub-title） */
.track-title { font-size: 15px; font-weight: 600; margin: 16px 0 8px; padding-left: 10px;
  border-left: 4px solid #2d8cf0; }
.dept-title, .sub-title { font-size: 14px; font-weight: 600; margin: 12px 0 6px; padding-left: 8px;
  border-left: 3px solid #2d8cf0; }
/* 主题行 / 话术短板列表（对应 .topic-row / .dot-list） */
.topic-list { display: flex; flex-direction: column; gap: 8px; margin: 8px 0; }
.topic-row { display: flex; align-items: center; gap: 10px; padding: 8px 12px; background: #f9fafb;
  border-radius: 6px; flex-wrap: wrap; }
.topic-name { font-size: 14px; font-weight: 500; }
.topic-count { font-size: 13px; color: #6b7280; }
.topic-sample { font-size: 13px; color: #9ca3af; }
.dot-list { margin: 8px 0 0; padding-left: 20px; }
.dot-list li { font-size: 13px; color: #374151; line-height: 1.8; }
/* 进度条（对应 n-progress line） */
.pg { display: flex; align-items: center; gap: 8px; }
.pg-track { flex: 1; height: 8px; border-radius: 4px; background: #ececf0; overflow: hidden; }
.pg-fill-ok { height: 100%; border-radius: 4px; background: #18a058; }
.pg-fill-warn { height: 100%; border-radius: 4px; background: #f0a020; }
.pg-text { font-size: 13px; min-width: 40px; }
/* 时段标签行 / 空态 */
.slot-list { margin-top: 14px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.slot-title { font-size: 13px; color: #6b7280; }
.slot-list .tag { background: #ecf5ff; color: #2d8cf0; }
.empty { padding: 40px 0; text-align: center; color: #9ca3af; }
.hint { margin: 6px 0 0; font-size: 12px; color: #9ca3af; }"""

_JS = "\n".join(
    [
        "document.querySelectorAll('.sec-head').forEach(function (head) {",
        "  head.addEventListener('click', function () { head.parentNode.classList.toggle('closed'); });",
        "});",
    ]
)


def _esc(value: Any) -> str:
    """
    HTML 转义任意插值（None 归一为 "-"）。分享页所有数据展示必须经此函数，防存储型 XSS。
    :param value: 原始值（数字/字符串/None）
    :type value: Any
    :return: 转义后的字符串
    :rtype: str
    """
    if value is None:
        return "-"
    return html.escape(str(value), quote=False)


def _fmt_duration(seconds: Optional[float]) -> str:
    """
    等待时长格式化（与前端 formatDuration 对齐：先整体四舍五入到整数秒再换算）。
    :param seconds: 等待秒数（None=未回复）
    :type seconds: Optional[float]
    :return: 如 "45s" / "2分30秒" / "1时5分" / "未回复"
    :rtype: str
    """
    if seconds is None:
        return "未回复"
    total = int(round(float(seconds)))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}分{total % 60}秒"
    return f"{total // 3600}时{(total % 3600) // 60}分"


def _fmt_rate(rate: Optional[float]) -> str:
    """
    比率格式化为百分比整数（与前端 formatRate 对齐，None/0 归零）。
    :param rate: 比率（0-1）
    :type rate: Optional[float]
    :return: 如 "23%"
    :rtype: str
    """
    if rate is None:
        return "0%"
    return f"{int(round(float(rate) * 100))}%"


def _fmt_msgtime(ms: Optional[int]) -> str:
    """
    毫秒时间戳格式化为 "MM-DD HH:MM:SS"（与前端 formatMsgtime 对齐，本地时区）。
    :param ms: 毫秒时间戳
    :type ms: Optional[int]
    :return: 时间字符串，无值返回 "-"
    :rtype: str
    """
    if not ms:
        return "-"
    d = datetime.fromtimestamp(ms / 1000)
    return d.strftime("%m-%d %H:%M:%S")


def _tag(label: str, kind: str = "default") -> str:
    """
    渲染圆角标签（对应 n-tag round size=small，label 经转义）。
    :param label: 标签文本
    :type label: str
    :param kind: 配色 info/success/warning/error/default
    :type kind: str
    :return: 标签 HTML
    :rtype: str
    """
    return f'<span class="tag tag-{html.escape(kind, quote=True)}">{_esc(label)}</span>'


def _esc_attr(value: Any) -> str:
    """
    HTML 属性上下文转义（含引号转义，防属性逃逸；仅用于 title 等固定提示属性）。
    :param value: 原始值
    :type value: Any
    :return: 转义后的字符串
    :rtype: str
    """
    return html.escape(str(value), quote=True)


def _stat(label: str, value: Any, tip: str = "") -> str:
    """
    渲染单个统计卡（对应 n-statistic；tip 非空时 label 带 help 提示样式 + title）。
    :param label: 指标名
    :type label: str
    :param value: 指标值（已格式化或原始值，内部转义）
    :type value: Any
    :param tip: 指标含义说明（hover title）
    :type tip: str
    :return: 统计卡 HTML
    :rtype: str
    """
    label_html = f'<span class="help" title="{_esc_attr(tip)}">{_esc(label)} ?</span>' if tip else _esc(label)
    return (
        f'<div class="stat"><div class="stat-label">{label_html}</div><div class="stat-value">{_esc(value)}</div></div>'
    )


def _stat_grid(cols: str, stats: List[str]) -> str:
    """
    渲染统计卡网格容器。
    :param cols: 列数样式类（cols-4 / cols-5）
    :type cols: str
    :param stats: 统计卡 HTML 列表
    :type stats: List[str]
    :return: 网格 HTML
    :rtype: str
    """
    return f'<div class="stat-grid {cols}">' + "".join(stats) + "</div>"


def _table(headers: List[str], rows: List[List[str]], wrap_cols: Optional[List[int]] = None) -> str:
    """
    渲染表格（对应 n-data-table size=small；行内容应为已构建的 HTML 片段，文本值须先经 _esc）。
    :param headers: 表头文本列表（内部转义）
    :type headers: List[str]
    :param rows: 行列表，每行为单元格 HTML 列表
    :type rows: List[List[str]]
    :param wrap_cols: 允许换行的列下标（长文本列，如问题/说明）
    :type wrap_cols: Optional[List[int]]
    :return: 表格 HTML（外层带横向滚动容器）
    :rtype: str
    """
    wrap = set(wrap_cols or [])
    head_cells = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body_rows = []
    for row in rows:
        cells = "".join(f"<td{' class="wrap"' if idx in wrap else ''}>{cell}</td>" for idx, cell in enumerate(row))
        body_rows.append(f"<tr>{cells}</tr>")
    body = "".join(body_rows)
    return (
        '<div class="tbl-wrap"><table class="tbl">'
        f"<thead><tr>{head_cells}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _track_title(text: str) -> str:
    """
    渲染轨道小节标题（对应页面 .track-title）。
    :param text: 标题文本
    :type text: str
    :return: 标题 HTML
    :rtype: str
    """
    return f'<div class="track-title">{_esc(text)}</div>'


def _dept_title(text: str) -> str:
    """
    渲染部门小节标题（对应页面 .dept-title）。
    :param text: 标题文本
    :type text: str
    :return: 标题 HTML
    :rtype: str
    """
    return f'<div class="dept-title">{_esc(text)}</div>'


def _sub_title(text: str) -> str:
    """
    渲染子小节标题（对应页面 .sub-title）。
    :param text: 标题文本
    :type text: str
    :return: 标题 HTML
    :rtype: str
    """
    return f'<div class="sub-title">{_esc(text)}</div>'


def _section(title: str, body_html: str, closed: bool = False) -> str:
    """
    渲染可折叠区块外壳（对应 n-collapse-item，closed=True 时默认折叠，点击头部展开/折叠）。
    :param title: 区块标题（内部转义）
    :type title: str
    :param body_html: 区块内容 HTML
    :type body_html: str
    :param closed: 是否默认折叠
    :type closed: bool
    :return: 区块 HTML
    :rtype: str
    """
    sec_cls = "sec closed" if closed else "sec"
    return (
        f'<section class="{sec_cls}">'
        '<div class="sec-head"><span class="sec-arrow"></span>'
        f'<span class="sec-title">{_esc(title)}</span></div>'
        f'<div class="sec-body">{body_html}</div>'
        "</section>"
    )


def _bucket_total(item: Dict[str, Any]) -> int:
    """
    汇总员工回复时间分桶计数（与前端 bucketTotal 对齐）。
    :param item: 含 reply_time_buckets 的员工项
    :type item: Dict[str, Any]
    :return: 分桶合计次数
    :rtype: int
    """
    buckets = item.get("reply_time_buckets") or {}
    return sum(int(buckets.get(b["key"], 0) or 0) for b in _REPLY_BUCKETS)


def _section_overview(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    一、一览图 KPI：8 个统计卡 + 回复时长分桶分布表（与页面模块一对齐）。
    :param data: overview_json
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    parts = [
        _stat_grid(
            "cols-4",
            [
                _stat("总回合数", data.get("total_turns", 0)),
                _stat("平均回复", _fmt_duration(data.get("avg_reply_seconds"))),
                _stat("已回复数", data.get("answered_count", 0)),
                _stat("超时数", data.get("timeout_count", 0)),
                _stat("超时率", _fmt_rate(data.get("timeout_rate"))),
                _stat("未回复数", data.get("unanswered_count", 0)),
                _stat("客户数", data.get("customer_count", 0)),
                _stat("员工数", data.get("staff_count", 0)),
            ],
        )
    ]
    buckets = data.get("buckets") or {}
    total = sum(int(buckets.get(b["key"], 0) or 0) for b in _OVERVIEW_BUCKETS) or 1
    rows = []
    for b in _OVERVIEW_BUCKETS:
        cnt = int(buckets.get(b["key"], 0) or 0)
        percent = f"{round(cnt / total * 1000) / 10}%"
        rows.append([_esc(b["label"]), _esc(cnt), _esc(percent)])
    parts.append(_dept_title("回复时长分桶分布（全部回合）"))
    parts.append(_table(["分桶", "次数", "占比"], rows))
    return "".join(parts)


def _section_timeout(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    四、超时会话清单：全量表格（与页面模块四对齐，去掉分页/导出）。
    :param data: {"items": 事件列表, "total": 总数, "truncated": 是否截断, "scope_note": 口径说明（月报）}
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    rows = []
    for item in data.get("items") or []:
        is_timeout = item.get("is_timeout")
        if is_timeout is None:
            timeout_tag = _tag("未回复")
        else:
            timeout_tag = _tag("是", "error") if is_timeout else _tag("否", "success")
        responder = "机器人" if item.get("responder_type") == 1 else _esc(item.get("staff_name"))
        rows.append(
            [
                _esc(item.get("room_name") or item.get("roomid")),
                _esc(item.get("customer_name") or item.get("customer_wx_user_id")),
                _esc(item.get("question_content")),
                _esc(_fmt_msgtime(item.get("question_msgtime"))),
                responder,
                _esc(_fmt_duration(item.get("reply_duration_seconds"))),
                timeout_tag,
            ]
        )
    parts: List[str] = []
    if data.get("scope_note"):
        # 月报口径说明（日报不带该字段，渲染行为不变）
        parts.append(f'<p class="hint">{_esc(data.get("scope_note"))}</p>')
    parts.append(
        _table(
            ["群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时"],
            rows,
            wrap_cols=[2],
        )
    )
    if data.get("truncated"):
        parts.append(f'<p class="hint">共 {data.get("total", 0)} 条，仅展示前 {len(rows)} 条</p>')
    return "".join(parts)


def _staff_rows(staffs: List[Dict[str, Any]]) -> List[List[str]]:
    """
    独占组员工表行构建（与页面 exclusiveColumns 对齐）。
    :param staffs: 员工统计项列表
    :type staffs: List[Dict[str, Any]]
    :return: 表格行列表
    :rtype: List[List[str]]
    """
    return [
        [
            _esc(s.get("staff_name") or s.get("responder_wx_user_id")),
            _esc(s.get("replied_room_count", 0)),
            _esc(s.get("message_count", 0)),
            _esc(_fmt_duration(s.get("avg_reply_seconds"))),
            _esc(_fmt_duration(s.get("median_reply_seconds"))),
            _esc(_fmt_duration(s.get("p90_reply_seconds"))),
            _esc(s.get("timeout_count", 0)),
            _esc(_fmt_rate(s.get("timeout_rate"))),
            _esc(s.get("miss_count", 0)),
        ]
        for s in staffs
    ]


def _replied_room_header(monthly: bool) -> str:
    """
    回复量表头文案：月报为群·日口径（每自然日每群记 1 整月累加），日报为时段内去重群数。

    :param monthly: 是否月报
    :type monthly: bool
    :return: 表头文案
    :rtype: str
    """
    return "回复量(群·日)" if monthly else "回复量(群)"


_MONTHLY_ROOM_SCOPE_NOTE = "回复量口径：每个自然日每个群记 1 次，整月累加"
_GROUP_REPLY_SCOPE_NOTE_MONTHLY = "回复量口径：员工在群发送过消息即计入，每个自然日每个群记 1 次，整月累加"


def _exclusive_headers(monthly: bool) -> List[str]:
    """
    独占组员工表表头（与页面 exclusiveColumns 对齐，回复量列随报告口径切换）。

    :param monthly: 是否月报
    :type monthly: bool
    :return: 表头列表
    :rtype: List[str]
    """
    return [
        "员工 / 回复人",
        _replied_room_header(monthly),
        "发送消息量",
        "平均等待",
        "中位等待",
        "P90",
        "超时数",
        "超时率",
        "漏接",
    ]


def _shared_headers(monthly: bool) -> List[str]:
    """
    共享组个人首响贡献表表头（与页面 sharedContribColumns 对齐，回复量列随报告口径切换）。

    :param monthly: 是否月报
    :type monthly: bool
    :return: 表头列表
    :rtype: List[str]
    """
    return [
        "首响员工",
        _replied_room_header(monthly),
        "首响次数",
        "发送消息量",
        "平均等待",
        "P90",
        "超时数",
        "超时率",
    ]


def _unmatched_headers(monthly: bool) -> List[str]:
    """
    未匹配回复人表表头（与页面 unmatchedColumns 对齐，回复量列随报告口径切换）。

    :param monthly: 是否月报
    :type monthly: bool
    :return: 表头列表
    :rtype: List[str]
    """
    return ["回复人企微ID", _replied_room_header(monthly), "回合数", "发送消息量"]


def _group_reply_headers(monthly: bool) -> List[str]:
    """
    员工群回复统计表表头（与页面 groupReplyColumns 对齐，回复量列随报告口径切换）。

    :param monthly: 是否月报
    :type monthly: bool
    :return: 表头列表
    :rtype: List[str]
    """
    return ["企微id", "员工名", _replied_room_header(monthly), "发送消息总数"]


def _section_staff(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    二、员工时效分布（独占 / 共享双轨）：覆盖统计卡、部门表、共享团队卡、个人首响贡献、
    分桶矩阵、未匹配回复人（与页面模块二对齐，P50/P90 以 title 提示）。
    :param data: staff_snapshot_json
    :type data: Dict[str, Any]
    :param monthly: 是否月报（True 时回复量列采用群·日口径并附口径注记）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    parts: List[str] = []
    if monthly:
        parts.append(f'<p class="hint">{_esc(_MONTHLY_ROOM_SCOPE_NOTE)}</p>')
    exclusive = data.get("exclusive") or {}
    coverage = exclusive.get("coverage") or {}

    parts.append(_track_title("独占组（单人单群 · 个人归责）"))
    parts.append(
        _stat_grid(
            "cols-5",
            [
                _stat("事件总数", coverage.get("total_event_count", 0)),
                _stat("已回复", coverage.get("answered_count", 0)),
                _stat("个人漏接", coverage.get("miss_count", 0)),
                _stat("机器人", coverage.get("bot_event_count", 0)),
                _stat("未匹配人工", coverage.get("unmatched_staff_event_count", 0)),
            ],
        )
    )
    dept_tables: List[str] = []
    for dept in exclusive.get("departments") or []:
        staffs = dept.get("staffs") or []
        if not staffs:
            continue
        dept_tables.append(_dept_title(dept.get("department_name") or "未命名部门"))
        dept_tables.append(_table(_exclusive_headers(monthly), _staff_rows(staffs)))
    # 未分配部门员工不纳入双轨统计：历史 JSON 残留数据也不再渲染
    if dept_tables:
        parts.append("".join(dept_tables))

    shared = data.get("shared") or {}
    team = shared.get("team") or {}
    parts.append(_track_title("共享组（多人多群 · 首响归属 + 团队漏接）"))
    parts.append(
        _stat_grid(
            "cols-4",
            [
                _stat(
                    "团队首响P50",
                    _fmt_duration(team.get("first_response_p50_seconds")),
                    tip=_P50_TIP,
                ),
                _stat(
                    "团队首响P90",
                    _fmt_duration(team.get("first_response_p90_seconds")),
                    tip=_P90_TIP,
                ),
                _stat("协同漏接数", team.get("team_miss_count", 0)),
                _stat("协同漏接率", _fmt_rate(team.get("team_miss_rate"))),
            ],
        )
    )
    contrib = shared.get("individual_contrib") or []
    if contrib:
        contrib_rows = [
            [
                _esc(s.get("staff_name") or s.get("responder_wx_user_id")),
                _esc(s.get("replied_room_count", 0)),
                _esc(s.get("first_response_count", 0)),
                _esc(s.get("message_count", 0)),
                _esc(_fmt_duration(s.get("avg_reply_seconds"))),
                _esc(_fmt_duration(s.get("p90_reply_seconds"))),
                _esc(s.get("timeout_count", 0)),
                _esc(_fmt_rate(s.get("timeout_rate"))),
            ]
            for s in contrib
        ]
        parts.append(_sub_title("个人首响贡献"))
        parts.append(_table(_shared_headers(monthly), contrib_rows))

    # 绑定员工回复时间细分矩阵（行=员工，列=回复时间段，值=次数）
    matrix_rows: List[List[str]] = []
    for dept in exclusive.get("departments") or []:
        for s in dept.get("staffs") or []:
            buckets = s.get("reply_time_buckets") or {}
            matrix_rows.append(
                [
                    _esc(dept.get("department_name") or "未命名部门"),
                    _esc(s.get("staff_name") or s.get("responder_wx_user_id")),
                    *[_esc(buckets.get(b["key"], 0) or 0) for b in _REPLY_BUCKETS],
                    _esc(_bucket_total(s)),
                ]
            )
    if matrix_rows:
        parts.append(_track_title("绑定员工回复时间细分（独占组）"))
        parts.append(
            _table(
                ["部门", "员工", *[b["label"] for b in _REPLY_BUCKETS], "合计"],
                matrix_rows,
            )
        )

    shared_matrix_rows: List[List[str]] = []
    for s in contrib:
        buckets = s.get("reply_time_buckets") or {}
        shared_matrix_rows.append(
            [
                _esc(s.get("staff_name") or s.get("responder_wx_user_id")),
                *[_esc(buckets.get(b["key"], 0) or 0) for b in _REPLY_BUCKETS],
                _esc(_bucket_total(s)),
            ]
        )
    if shared_matrix_rows:
        parts.append(_track_title("绑定员工回复时间细分（共享组 · 首响归属）"))
        parts.append(
            _table(
                ["员工", *[b["label"] for b in _REPLY_BUCKETS], "合计"],
                shared_matrix_rows,
            )
        )

    unmatched = data.get("unmatched_responders") or []
    if unmatched:
        parts.append(_track_title("未匹配回复人（待维护绑定/员工主数据）"))
        unmatched_rows = [
            [
                _esc(u.get("responder_wx_user_id")),
                _esc(u.get("replied_room_count", 0)),
                _esc(u.get("reply_count", 0)),
                _esc(u.get("message_count", 0)),
            ]
            for u in unmatched
        ]
        parts.append(_table(_unmatched_headers(monthly), unmatched_rows))
    return "".join(parts)


def _group_reply_rows(items: List[Dict[str, Any]]) -> List[List[str]]:
    """
    员工群回复统计项转表格行（组内行序保持接口返回的回复量(群)降序）。
    :param items: 统计项列表
    :type items: List[Dict[str, Any]]
    :return: 表格行列表
    :rtype: List[List[str]]
    """
    return [
        [
            _esc(i.get("responder_wx_user_id")),
            _esc(i.get("staff_name")),
            _esc(i.get("replied_room_count", 0)),
            _esc(i.get("message_count", 0)),
        ]
        for i in items
    ]


def _section_group_reply(items: List[Dict[str, Any]], monthly: bool = False) -> str:
    """
    三、员工群回复统计（全群口径，纯消息口径：发送过消息即计入，与页面模块三对齐）：按部门分表展示，
    分组规则与前端一致——存在任一部门id非空的项即进入分组模式（部门id升序，部门名空回退"未命名部门"），
    部门为空的项归入末尾「未分配部门」表；全部无部门信息（历史数据）回退单张总表。
    :param items: 统计项列表
    :type items: List[Dict[str, Any]]
    :param monthly: 是否月报（True 时回复量列采用群·日口径并附口径注记）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    if not any(i.get("department_id") is not None for i in items):
        table = _table(_group_reply_headers(monthly), _group_reply_rows(items))
        return f'<p class="hint">{_esc(_GROUP_REPLY_SCOPE_NOTE_MONTHLY)}</p>{table}' if monthly else table

    grouped: Dict[int, Dict[str, Any]] = {}
    unassigned: List[Dict[str, Any]] = []
    for i in items:
        department_id = i.get("department_id")
        if department_id is None:
            unassigned.append(i)
            continue
        grouped.setdefault(department_id, {"department_name": i.get("department_name") or "", "items": []})[
            "items"
        ].append(i)

    parts: List[str] = []
    if monthly:
        parts.append(f'<p class="hint">{_esc(_GROUP_REPLY_SCOPE_NOTE_MONTHLY)}</p>')
    for department_id in sorted(grouped):
        entry = grouped[department_id]
        parts.append(_dept_title(entry["department_name"] or "未命名部门"))
        parts.append(_table(_group_reply_headers(monthly), _group_reply_rows(entry["items"])))
    if unassigned:
        parts.append(_dept_title("未分配部门"))
        parts.append(_table(_group_reply_headers(monthly), _group_reply_rows(unassigned)))
    return "".join(parts)


def _section_behavior(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    五、行为数据：统计卡 + 发言时段分布标签（与页面模块五对齐）。
    :param data: behavior_analysis_json
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    layers = data.get("customer_active_layers") or {}
    parts = [
        _stat_grid(
            "cols-4",
            [
                _stat("客户消息总数", data.get("customer_message_count", 0)),
                _stat("@客服次数", data.get("at_service_count", 0)),
                _stat("活跃客户(≥10条)", layers.get("active", 0)),
                _stat("潜水客户(<3条)", layers.get("lurker", 0)),
            ],
        )
    ]
    slot_dist = data.get("slot_distribution") or {}
    if slot_dist:
        tags = [
            _tag(f"{_BEHAVIOR_SLOT_LABELS.get(k, k)}：{v.get('count', 0)} ({v.get('percent', 0)}%)")
            for k, v in slot_dist.items()
        ]
        parts.append('<div class="slot-list"><span class="slot-title">发言时段分布：</span>' + "".join(tags) + "</div>")
    return "".join(parts)


def _section_demand(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    六、诉求内容分析：主题分布列表 + 诉求分类表（与页面模块六对齐，去掉"查看聊天"操作列）。
    :param data: demand_analysis_json
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    parts: List[str] = []
    topics = data.get("topics") or []
    if topics:
        rows = []
        for idx, t in enumerate(topics, 1):
            sample = (
                f'<span class="topic-sample">{_esc(t.get("sample_question"))}</span>'
                if t.get("sample_question")
                else ""
            )
            rows.append(
                f'<div class="topic-row">{_tag(f"#{idx}", "info")}'
                f'<span class="topic-name">{_esc(t.get("topic"))}</span>'
                f'<span class="topic-count">{_esc(t.get("count", 0))} 次</span>{sample}</div>'
            )
        parts.append(_sub_title("主题分布"))
        parts.append('<div class="topic-list">' + "".join(rows) + "</div>")
    demands = data.get("demands") or []
    if demands:
        demand_rows = []
        for d in demands:
            cat = _DEMAND_CATS.get(
                d.get("category") or "",
                {"label": d.get("category") or "-", "kind": "default"},
            )
            demand_rows.append(
                [
                    _tag(cat["label"], cat["kind"]),
                    _esc(d.get("title")),
                    _esc(d.get("detail")),
                    _esc(d.get("customer_name") or d.get("customer_wx_user_id")),
                    _esc(d.get("room_name") or d.get("roomid")),
                ]
            )
        parts.append(_sub_title("诉求分类"))
        parts.append(_table(["类别", "诉求", "说明", "客户", "群"], demand_rows, wrap_cols=[1, 2]))
    return "".join(parts)


def _section_service(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    七、服务效果分析：解决率进度条 + 闭环统计 + 话术短板 + 问题表（与页面模块七对齐）。
    :param data: service_quality_json
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    rate = data.get("resolution_rate")
    pct = int(round((float(rate) if rate is not None else 0) * 100))
    fill_cls = "pg-fill-ok" if (rate is not None and rate >= 0.8) else "pg-fill-warn"
    parts = [
        _stat_grid(
            "cols-3",
            [
                f'<div class="stat"><div class="stat-label">一次性解决率</div>'
                f'<div class="pg"><div class="pg-track"><div class="{fill_cls}" style="width:{pct}%"></div></div>'
                f'<span class="pg-text">{pct}%</span></div></div>',
                _stat("闭环数", data.get("closed_loop_count", 0)),
                _stat("未闭环数", data.get("unresolved_count", 0)),
            ],
        )
    ]
    shortcomings = data.get("script_shortcomings") or []
    if shortcomings:
        parts.append(_sub_title("话术短板"))
        parts.append('<ul class="dot-list">' + "".join(f"<li>{_esc(s)}</li>" for s in shortcomings) + "</ul>")
    issues = data.get("issues") or []
    if issues:
        issue_rows = [
            [
                _esc(_SERVICE_CATS.get(i.get("category") or "", i.get("category") or "-")),
                _esc(i.get("description")),
                _esc(i.get("staff_name")),
            ]
            for i in issues
        ]
        parts.append(_sub_title("服务质量问题"))
        parts.append(_table(["类别", "描述", "员工"], issue_rows, wrap_cols=[1]))
    return "".join(parts)


def _section_product(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    八、产品/活动问题表（与页面模块八对齐，去掉"查看聊天"操作列）。
    :param data: product_issues_json
    :type data: Dict[str, Any]
    :return: 区块内容 HTML
    :rtype: str
    """
    rows = []
    for p in data.get("items") or []:
        severity = p.get("severity") or "-"
        rows.append(
            [
                _tag(_PRODUCT_KINDS.get(p.get("kind") or "", p.get("kind") or "-")),
                _esc(p.get("title")),
                _esc(p.get("detail")),
                _tag(severity, _SEVERITY_KINDS.get(severity, "default")),
                _esc(p.get("customer_name") or p.get("customer_wx_user_id")),
                _esc(p.get("room_name") or p.get("roomid")),
            ]
        )
    return _table(["类别", "问题", "建议", "严重度", "客户", "群"], rows, wrap_cols=[1, 2])


def _section_volume(items: List[Dict[str, Any]], monthly: bool = False) -> str:
    """
    九、客户咨询量 TOP：排名/客户/咨询回合数（与页面模块九对齐）。
    :param items: 咨询量统计项列表
    :type items: List[Dict[str, Any]]
    :return: 区块内容 HTML
    :rtype: str
    """
    rows = [
        [
            _esc(idx),
            _esc(i.get("customer_name") or i.get("customer_wx_user_id")),
            _esc(i.get("turn_count", 0)),
        ]
        for idx, i in enumerate(items, 1)
    ]
    return _table(["排名", "客户", "咨询回合数"], rows)


# 模块渲染注册表：(context.modules 键, 区块标题, 渲染函数)，顺序与页面九大模块一致
_SECTION_RENDERERS = [
    ("overview", "一、一览图 KPI", _section_overview),
    ("staff", "二、员工时效分布（独占 / 共享双轨）", _section_staff),
    ("group_reply", "三、员工群回复统计（全群口径）", _section_group_reply),
    ("timeout", "四、超时会话清单（按超时阈值）", _section_timeout),
    ("behavior", "五、行为数据", _section_behavior),
    ("demand", "六、诉求内容分析", _section_demand),
    ("service", "七、服务效果分析", _section_service),
    ("product", "八、产品 / 活动问题", _section_product),
    ("volume", "九、客户咨询量 TOP", _section_volume),
]


def render_share_html(context: Dict[str, Any]) -> str:
    """
    把分享上下文渲染为完整自包含 HTML 页面（与前端报告页面观感一致，免登录可直开）。
    空模块（None）整块省略；全部为空时渲染空态提示。
    折叠策略：默认仅展开第一个区块，其余区块折叠（点击区块头可展开）。
    :param context: {"report_date": str, "slot_label": str, "monthly": bool, "modules": {模块键: 数据或 None}}
    :type context: Dict[str, Any]
    :return: 完整 HTML 文档字符串
    :rtype: str
    """
    report_date = _esc(context.get("report_date"))
    slot_label = _esc(context.get("slot_label"))
    monthly = bool(context.get("monthly"))
    modules = context.get("modules") or {}

    sections: List[str] = []
    for key, title, renderer in _SECTION_RENDERERS:
        data = modules.get(key)
        if not data:
            continue
        body = renderer(data, monthly)
        if body:
            sections.append(_section(title, body, closed=bool(sections)))

    body_html = (
        f'<div class="page-head"><div class="page-title">聊天分析报告</div>'
        f'<div class="page-meta"><span>报告日期：{report_date}</span><span class="sep">·</span>'
        f"<span>时段：{slot_label}</span></div></div>"
    )
    body_html += "".join(sections) if sections else '<div class="empty">暂无数据</div>'

    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="zh-CN">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>聊天分析报告 {report_date} {slot_label}</title>",
            f"<style>{_CSS}</style>",
            "</head>",
            f'<body><div class="report">{body_html}</div>',
            f"<script>{_JS}</script>",
            "</body>",
            "</html>",
        ]
    )
