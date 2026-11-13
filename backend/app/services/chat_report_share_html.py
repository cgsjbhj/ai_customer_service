#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_report_share_html.py
# @Author: 万思磊
# @Date: 2026/8/26
# @Desc: 聊天分析报告分享页渲染 — 从报告结构化数据生成单文件自包含 HTML（内联 CSS + 原生 JS），
#        左侧栏目导航 + 内容区切换（平滑动画），各栏目工具条筛选 / 客户端分页 / CSV 导出；
#        栏目集含「需求分析清单」与恢复的「诉求内容分析」（2026-09 起并存），编号随实际渲染栏目连续重排（月报六栏）。
#        所有数据插值经 HTML 转义防存储型 XSS；纯渲染模块：不触 DB/Redis/COS，
#        context 由 chat_report_share_service 组装。

import html
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# ── 样式配色说明（与前端页面配色对齐，页面改版时在下文 _CSS 内单点同步） ──────────
# 主色 #2d8cf0（导航高亮/区块标题竖条，ChatAnalysisView .sub-title/.track-title）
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
# 栏目中文序号（编号随实际渲染栏目连续重排：日报九栏一~九，月报六栏一~六）
_CN_NUMERALS: Tuple[str, ...] = (
    "一",
    "二",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "十一",
    "十二",
)

# 页面样式（纯字符串常量，配色与前端页面一致，页面改版时在此单点同步）
_CSS = """* { box-sizing: border-box; }
body { margin: 0; background: #f5f7f9; color: #1f2937;
  font: 14px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB",
  "Microsoft YaHei", sans-serif; }
.report { max-width: 1100px; margin: 0 auto; padding: 12px; }
/* 头部卡片（对应页面筛选卡）：标题区 + 移动端导航开关 + 导出全部 */
.page-head { background: #fff; border-radius: 4px; padding: 14px 20px; margin-bottom: 16px;
  box-shadow: 0 1px 2px rgba(0,0,0,.04); display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.page-head .head-main { flex: 1; min-width: 220px; }
.page-title { font-size: 18px; font-weight: 600; }
.page-meta { margin-top: 6px; font-size: 13px; color: #6b7280; }
.page-meta .sep { margin: 0 8px; }
.nav-toggle { display: none; padding: 6px 12px; border: 1px solid #dcdfe6; border-radius: 4px;
  background: #fff; color: #4b5563; font: inherit; font-size: 13px; cursor: pointer; }
.nav-toggle:hover { border-color: #2d8cf0; color: #2d8cf0; }
/* 布局：左侧栏目导航 + 右侧内容区 */
.layout { display: flex; gap: 12px; align-items: flex-start; }
.side-nav { width: 205px; flex: none; position: sticky; top: 12px; background: #fff; border-radius: 4px;
  box-shadow: 0 1px 2px rgba(0,0,0,.04); padding: 8px 0; max-height: calc(100vh - 24px); overflow-y: auto; }
.nav-item { padding: 9px 14px; font-size: 13.5px; color: #374151; cursor: pointer;
  border-left: 3px solid transparent; transition: all .15s; }
.nav-item:hover { color: #2d8cf0; background: #f7fbff; }
.nav-item.active { color: #2d8cf0; border-left-color: #2d8cf0; background: #f2f8ff; font-weight: 600; }
.nav-close { display: none; padding: 8px 14px; font-size: 13px; color: #9ca3af; cursor: pointer; }
.content { flex: 1; min-width: 0; }
/* 区块卡片：仅当前选中栏目可见，切换带淡入上移动画 */
.sec { display: none; background: #fff; border-radius: 4px; margin-bottom: 12px;
  box-shadow: 0 1px 2px rgba(0,0,0,.04); overflow: hidden; }
.sec.active { display: block; }
.sec.enter { animation: secEnter .25s ease-out; }
@keyframes secEnter { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
.sec-head { display: flex; align-items: center; padding: 12px 16px; }
.sec-title { font-size: 15px; font-weight: 600; }
.sec-body { padding: 4px 16px 16px; }
/* 统计卡（对应 n-statistic 网格） */
.stat-grid { display: grid; gap: 14px 12px; margin: 8px 0 4px; }
.cols-3 { grid-template-columns: repeat(3, 1fr); }
.cols-4 { grid-template-columns: repeat(4, 1fr); }
.cols-5 { grid-template-columns: repeat(5, 1fr); }
@media (max-width: 640px) { .cols-3, .cols-4, .cols-5 { grid-template-columns: repeat(2, 1fr); } }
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
/* 话术短板列表（对应 .dot-list） */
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
.hint { margin: 6px 0 0; font-size: 12px; color: #9ca3af; }
/* 筛选工具条（chips / 下拉 / 搜索 / 计数） */
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 10px 0 6px; }
.tb-search { flex: 1 1 200px; min-width: 160px; padding: 6px 10px; border: 1px solid #dcdfe6;
  border-radius: 4px; font: inherit; font-size: 13px; color: #1f2937; background: #fff; }
.tb-search:focus { outline: none; border-color: #2d8cf0; box-shadow: 0 0 0 2px rgba(45,140,240,.12); }
.tb-select { padding: 6px 8px; border: 1px solid #dcdfe6; border-radius: 4px; font: inherit;
  font-size: 13px; background: #fff; color: #1f2937; }
.tb-label { font-size: 13px; color: #6b7280; }
.tb-count { font-size: 12px; color: #9ca3af; white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { padding: 3px 11px; border: 1px solid #e5e7eb; background: #fff; border-radius: 999px;
  font: inherit; font-size: 12px; color: #4b5563; cursor: pointer; transition: all .15s; }
.chip:hover { border-color: #2d8cf0; color: #2d8cf0; }
.chip.active { background: #2d8cf0; border-color: #2d8cf0; color: #fff; }
/* 客户端分页 */
.pager { display: flex; align-items: center; gap: 8px; margin: 10px 0 2px; font-size: 12px; color: #6b7280; }
.pager button { padding: 3px 10px; border: 1px solid #dcdfe6; background: #fff; border-radius: 4px;
  font: inherit; font-size: 12px; cursor: pointer; color: #4b5563; }
.pager button:hover:not(:disabled) { border-color: #2d8cf0; color: #2d8cf0; }
.pager button:disabled { opacity: .45; cursor: default; }
.pg-info b { color: #2d8cf0; font-weight: 600; }
/* 提示条 */
.tip-bar { font-size: 12px; color: #6b7280; background: #f7faff; border: 1px solid #e3eefc;
  border-radius: 4px; padding: 6px 10px; margin: 6px 0 8px; }
.tip-bar b { color: #2d8cf0; }
/* 导出按钮（栏目级 + 页面级导出全部） */
.exp-btn { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px;
  border: 1px solid #d9dce3; border-radius: 4px; background: #fff; color: #4b5563; font: inherit;
  font-size: 12px; cursor: pointer; transition: all .15s; flex: none; }
.exp-btn:hover { border-color: #2d8cf0; color: #2d8cf0; background: #f2f8ff; }
.exp-btn::before { content: "\\21E9"; font-size: 11px; line-height: 1; }
/* 需求分析清单：组分块行 / 客户标签 / 优先级药丸 */
.group-row td { background: #f3f7fd; font-weight: 600; color: #1a4b8c; font-size: 12.5px; letter-spacing: .5px; }
.req-tbl { table-layout: fixed; }
.req-tbl th:nth-child(1) { width: 34%; }
.req-tbl th:nth-child(2) { width: 26%; }
.req-tbl th:nth-child(3) { width: 8%; }
.req-tbl th:nth-child(4) { width: 12%; }
.req-tbl th:nth-child(5) { width: 20%; }
.req-tbl td.wrap { min-width: 0; }
.demand-tbl { table-layout: fixed; }
.demand-tbl th:nth-child(1) { width: 14%; }
.demand-tbl th:nth-child(2) { width: 30%; }
.demand-tbl th:nth-child(3) { width: 36%; }
.demand-tbl th:nth-child(4) { width: 20%; }
.room-sub { color: #9ca3af; font-size: 12px; }
.cust-tag { display: inline-block; margin: 0 4px 3px 0; padding: 1px 8px; border-radius: 3px;
  font-size: 12px; color: #1a6fd4; background: #eef5ff; border: 1px solid #d6e6fb; cursor: pointer;
  transition: all .15s; white-space: nowrap; }
.cust-tag:hover { background: #2d8cf0; border-color: #2d8cf0; color: #fff; }
.prio { display: inline-block; padding: 1px 9px; border-radius: 999px; font-size: 12px;
  font-weight: 600; line-height: 1.7; }
.prio-p1 { background: rgba(208,48,80,.1); color: #d03050; }
.prio-p2 { background: rgba(240,160,32,.14); color: #c47f0a; }
.prio-p3 { background: #f4f4f5; color: #6b7280; }
/* 实施/回访纪要：提交情况汇总条（蓝底） + 卡片流 */
.minutes-summary { margin: 10px 0 4px; padding: 8px 12px; background: #ecf5ff; border: 1px solid #d6e6fb;
  border-radius: 4px; font-size: 13px; color: #1a4b8c; line-height: 1.9; }
.minutes-summary .ms-title { font-weight: 600; }
.minutes-summary .ms-zero { color: #d03050; }
/* 纪要按组折叠块：组头（组名+组内统计）+ 组内卡片网格；默认仅首组展开 */
.min-group { margin-top: 10px; border: 1px solid #ececf0; border-radius: 6px; background: #fff; }
.min-group > summary { display: flex; align-items: center; flex-wrap: wrap; gap: 8px;
  padding: 9px 12px; cursor: pointer; list-style: none; user-select: none; }
.min-group > summary::-webkit-details-marker { display: none; }
.min-group > summary::before { content: "▸"; color: #9ca3af; transition: transform .2s; }
.min-group[open] > summary::before { transform: rotate(90deg); }
.mg-name { font-size: 13.5px; font-weight: 600; color: #374151; }
.mg-meta { font-size: 12px; color: #6b7280; }
.mg-zero { color: #d03050; }
.min-group .minutes-cards { margin: 0; padding: 0 12px 12px; }
.minutes-cards { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: 10px; }
.min-card { border: 1px solid #ececf0; border-radius: 6px; padding: 10px 12px; background: #fafbfc; }
.min-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.min-name { font-size: 13.5px; font-weight: 600; color: #5b21b6; }
.min-time { margin-left: auto; font-size: 12px; color: #9ca3af; }
.min-dedup { font-size: 12px; color: #c47f0a; background: rgba(240,160,32,.12);
  border-radius: 999px; padding: 0 9px; line-height: 1.8; }
.min-base { margin-top: 6px; font-size: 12.5px; color: #4b5563; white-space: pre-wrap; word-break: break-word; }
.mc-row { display: flex; gap: 8px; margin-top: 7px; font-size: 12.5px; line-height: 1.75; }
.mc-row .mc-text { flex: 1; color: #374151; word-break: break-word; }
.mc-tag { flex: none; padding: 0 8px; border-radius: 4px; font-size: 12px; line-height: 1.9; white-space: nowrap; }
.mc-ps { background: rgba(45,140,240,.1); color: #2d8cf0; }
.mc-work { background: rgba(124,58,237,.1); color: #7c3aed; }
.mc-boss { background: rgba(192,38,211,.1); color: #c026d3; }
.mc-anomaly { background: rgba(240,160,32,.14); color: #c47f0a; }
.mc-tip { background: rgba(24,160,88,.1); color: #18a058; }
.min-original { margin-top: 8px; }
.min-original summary { cursor: pointer; font-size: 12.5px; color: #2d8cf0; user-select: none; }
.min-original summary:hover { text-decoration: underline; }
.min-original pre { margin: 6px 0 0; padding: 8px 10px; background: #f5f7f9; border-radius: 4px;
  font: 12px/1.7 -apple-system, "PingFang SC", "Microsoft YaHei", monospace, sans-serif;
  white-space: pre-wrap; word-break: break-word; color: #374151; }
/* toast 反馈 */
.toast { position: fixed; left: 50%; bottom: 34px; transform: translate(-50%, 10px);
  background: rgba(31,41,55,.93); color: #fff; font-size: 13px; padding: 8px 16px; border-radius: 6px;
  opacity: 0; transition: all .25s; z-index: 80; pointer-events: none; max-width: 80vw; }
.toast.show { opacity: 1; transform: translate(-50%, 0); }
/* 筛选/分页隐藏工具类 */
.hidden, .pg-hidden { display: none !important; }
/* 移动端遮罩（默认不渲染） */
.nav-mask { display: none; }
/* 窄屏：导航收纳为左侧抽屉 */
@media (max-width: 768px) {
  .layout { display: block; }
  .side-nav { position: fixed; left: 0; top: 0; bottom: 0; width: 225px; max-height: none;
    border-radius: 0; z-index: 70; transform: translateX(-102%); transition: transform .25s ease;
    padding: 12px 0; }
  body.nav-open .side-nav { transform: none; box-shadow: 6px 0 24px rgba(0,0,0,.12); }
  .nav-mask { display: block; position: fixed; inset: 0; background: rgba(17,24,39,.28);
    opacity: 0; pointer-events: none; transition: opacity .25s; z-index: 65; }
  body.nav-open .nav-mask { opacity: 1; pointer-events: auto; }
  .nav-toggle { display: inline-flex; }
  .nav-close { display: block; }
  .minutes-cards { grid-template-columns: 1fr; }
}"""

# 页面交互脚本（纯字符串模板；__SHARE_LABEL__ 在构建时替换为 json.dumps 的安全字面量）。
# 功能：栏目切换（平滑动画）/ 移动端导航抽屉 / 通用筛选控制器（chips+下拉+搜索+计数+分页）/
# 空组块联动隐藏 / CSV 导出（栏目级 + 全量）/ 需求清单客户名 → 超时清单筛选跳转 / toast 反馈
_JS_TEMPLATE = """(function () {
'use strict';
var CONFIG = { label: __SHARE_LABEL__ };
var sections = Array.prototype.slice.call(document.querySelectorAll('main.content section.sec'));
var navItems = Array.prototype.slice.call(document.querySelectorAll('.side-nav .nav-item'));

/* ---------- 栏目切换（仅一个栏目可见 + 淡入动画） ---------- */
function activate(key) {
  sections.forEach(function (s) { s.classList.toggle('active', s.id === 'sec-' + key); });
  navItems.forEach(function (n) { n.classList.toggle('active', n.getAttribute('data-target') === key); });
  var el = document.getElementById('sec-' + key);
  if (el) { el.classList.remove('enter'); void el.offsetWidth; el.classList.add('enter'); }
  document.body.classList.remove('nav-open');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
navItems.forEach(function (n) {
  n.addEventListener('click', function () { activate(n.getAttribute('data-target')); });
});

/* ---------- 移动端导航抽屉 ---------- */
var navToggle = document.getElementById('navToggle');
if (navToggle) navToggle.addEventListener('click', function () { document.body.classList.toggle('nav-open'); });
var navMask = document.getElementById('navMask');
if (navMask) navMask.addEventListener('click', function () { document.body.classList.remove('nav-open'); });
var navClose = document.getElementById('navClose');
if (navClose) navClose.addEventListener('click', function () { document.body.classList.remove('nav-open'); });

/* ---------- toast 反馈 ---------- */
var toastEl = document.getElementById('toast');
var toastTimer = null;
function toast(msg) {
  if (!toastEl) return;
  toastEl.textContent = msg;
  toastEl.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, 2200);
}

/* ---------- 通用筛选控制器：chips/下拉（data-dim）+ 搜索 + 计数 + 客户端分页 ---------- */
function makeCtrl(section) {
  var rows = Array.prototype.slice.call(section.querySelectorAll('table.tbl tbody tr, .min-card'));
  var st = { q: '', vals: {}, page: 1, size: parseInt(section.getAttribute('data-page-size'), 10) || 0 };
  section.querySelectorAll('[data-dim]').forEach(function (ctrl) {
    var dim = ctrl.getAttribute('data-dim');
    st.vals[dim] = '__ALL__';
    if (ctrl.classList.contains('chips')) {
      ctrl.addEventListener('click', function (e) {
        var chip = e.target.closest('.chip');
        if (!chip) return;
        ctrl.querySelectorAll('.chip').forEach(function (c) { c.classList.remove('active'); });
        chip.classList.add('active');
        st.vals[dim] = chip.getAttribute('data-val');
        apply(true);
      });
    } else {
      ctrl.addEventListener('change', function () { st.vals[dim] = ctrl.value; apply(true); });
    }
  });
  var search = section.querySelector('[data-role="search"]');
  if (search) search.addEventListener('input', function () { st.q = this.value.trim(); apply(true); });
  var pagerHost = section.querySelector('[data-pager]');
  var countEl = section.querySelector('[data-count]');

  function rowMatch(tr) {
    if (st.q && tr.textContent.toLowerCase().indexOf(st.q.toLowerCase()) < 0) return false;
    for (var dim in st.vals) {
      var v = st.vals[dim];
      if (v !== '__ALL__' && tr.getAttribute('data-' + dim) !== v) return false;
    }
    return true;
  }

  function renderPager(pages, total) {
    if (!pagerHost || st.size <= 0) return;
    pagerHost.innerHTML = '';
    var prev = document.createElement('button');
    prev.type = 'button'; prev.textContent = '上一页'; prev.disabled = st.page <= 1;
    prev.onclick = function () { st.page--; apply(false); };
    var info = document.createElement('span');
    info.className = 'pg-info';
    info.innerHTML = '共 <b>' + total + '</b> 条 · 第 ' + st.page + ' / ' + pages + ' 页';
    var next = document.createElement('button');
    next.type = 'button'; next.textContent = '下一页'; next.disabled = st.page >= pages;
    next.onclick = function () { st.page++; apply(false); };
    pagerHost.appendChild(prev); pagerHost.appendChild(info); pagerHost.appendChild(next);
  }

  function apply(resetPage) {
    if (resetPage) st.page = 1;
    var shown = [];
    rows.forEach(function (tr) {
      var isGroup = tr.classList.contains('group-row');
      var ok = isGroup ? true : rowMatch(tr);
      tr.classList.toggle('hidden', !ok);
      if (ok && !isGroup) shown.push(tr);
    });
    /* 需求清单组标题行：该组无可见明细时整体隐藏 */
    rows.forEach(function (tr) {
      if (!tr.classList.contains('group-row')) return;
      var g = tr.getAttribute('data-group');
      var any = shown.some(function (r) { return r.getAttribute('data-group') === g; });
      tr.classList.toggle('hidden', !any);
    });
    rows.forEach(function (tr) { tr.classList.remove('pg-hidden'); });
    var pages = 1;
    if (st.size > 0) {
      pages = Math.max(1, Math.ceil(shown.length / st.size));
      if (st.page > pages) st.page = pages;
      shown.forEach(function (tr, i) {
        if (i < (st.page - 1) * st.size || i >= st.page * st.size) tr.classList.add('pg-hidden');
      });
    }
    renderPager(pages, shown.length);
    /* 部门/轨道小节（标题 + 表格块）：表格全空时整块隐藏（仅 data-block 标记的表格参与） */
    Array.prototype.forEach.call(section.querySelectorAll('.tbl-wrap[data-block]'), function (wrap) {
      var any = wrap.querySelectorAll('tbody tr:not(.hidden):not(.pg-hidden)').length > 0;
      wrap.classList.toggle('hidden', !any);
      var prev = wrap.previousElementSibling;
      if (prev && (prev.classList.contains('dept-title') || prev.classList.contains('track-title')
        || prev.classList.contains('sub-title'))) prev.classList.toggle('hidden', !any);
    });
    /* 纪要组块（details.min-group）：无命中卡片整块隐藏；筛选生效自动展开命中组，
       清空筛选恢复默认折叠态（仅首组展开，与服务端初始标记一致） */
    var minGroups = Array.prototype.slice.call(section.querySelectorAll('details.min-group'));
    if (minGroups.length) {
      var filterActive = !!st.q || Object.keys(st.vals).some(function (k) { return st.vals[k] !== '__ALL__'; });
      minGroups.forEach(function (g, gi) {
        var any = g.querySelectorAll('.min-card:not(.hidden)').length > 0;
        g.classList.toggle('hidden', !any);
        if (any) g.open = filterActive || gi === 0;
      });
    }
    if (countEl) countEl.textContent = '筛选结果 ' + shown.length + ' 条';
  }

  apply(false);
  return { st: st, apply: apply, section: section };
}
var CTRLS = {};
sections.forEach(function (s) { CTRLS[s.getAttribute('data-key')] = makeCtrl(s); });

/* ---------- CSV 导出（客户端，\\ufeff BOM，Excel 可直接打开；仅导出当前筛选可见行） ---------- */
function csvCell(v) {
  v = (v === null || v === undefined) ? '' : String(v);
  if (/[",\\r\\n]/.test(v)) v = '"' + v.replace(/"/g, '""') + '"';
  return v;
}
function sectionCsv(section) {
  var titleEl = section.querySelector('.sec-title');
  var lines = [titleEl ? titleEl.textContent.trim() : ''];
  Array.prototype.forEach.call(section.querySelectorAll('table.tbl'), function (tb) {
    var out = [];
    if (tb.tHead && tb.tHead.rows[0]) {
      out.push(Array.prototype.map.call(tb.tHead.rows[0].cells, function (c) {
        return csvCell(c.textContent.trim());
      }).join(','));
    }
    Array.prototype.forEach.call(tb.tBodies[0].rows, function (tr) {
      // 仅过滤被筛选隐藏的行（hidden）；分页隐藏的行（pg-hidden）照常导出——导出=当前筛选命中的全部数据行
      if (tr.classList.contains('hidden')) return;
      out.push(Array.prototype.map.call(tr.cells, function (c) {
        return csvCell(c.textContent.trim());
      }).join(','));
    });
    if (out.length > 1) lines.push(out.join('\\r\\n'));
  });
  return lines.join('\\r\\n\\r\\n');
}
function safeName(t) { return t.replace(/[\\/\\\\:*?"<>|\\s、（）()]+/g, ''); }
function download(name, text) {
  var blob = new Blob(['\\ufeff' + text], { type: 'text/csv;charset=utf-8;' });
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 150);
}
document.addEventListener('click', function (e) {
  var btn = e.target.closest ? e.target.closest('.exp-btn') : null;
  if (!btn) return;
  if (btn.getAttribute('data-export') === 'all') {
    var parts = sections.map(sectionCsv).filter(function (t) { return t && t.trim(); });
    if (!parts.length) { toast('暂无可导出内容'); return; }
    download(CONFIG.label + '_全量导出.csv', parts.join('\\r\\n\\r\\n\\r\\n'));
    toast('已导出全部 ' + sections.length + ' 个栏目');
    return;
  }
  var sec = document.getElementById('sec-' + btn.getAttribute('data-export'));
  if (!sec) return;
  var title = sec.querySelector('.sec-title').textContent.trim();
  download(CONFIG.label + '_' + safeName(title) + '.csv', sectionCsv(sec));
  toast('已导出：' + title);
});

/* ---------- 需求清单客户名 → 跳转超时会话清单并按该客户筛选 ---------- */
document.addEventListener('click', function (e) {
  var t = e.target.closest ? e.target.closest('.cust-tag[data-cust]') : null;
  if (!t) return;
  var name = t.getAttribute('data-cust');
  activate('timeout');
  var sec = document.getElementById('sec-timeout');
  var search = sec ? sec.querySelector('[data-role="search"]') : null;
  if (search) search.value = name;
  var ctrl = CTRLS['timeout'];
  if (ctrl) { ctrl.st.q = name; ctrl.apply(true); }
  toast('已按客户「' + name + '」筛选超时会话清单');
});
})();"""


def _build_js(label: str) -> str:
    """
    构建页面脚本：把导出文件名标签注入 JS 模板（json.dumps 生成安全字面量，防脚本注入）。

    :param label: 导出文件名前缀（如 "聊天分析报告_2026-09-21_白天(09:00-18:30)"）
    :type label: str
    :return: 完整页面脚本字符串
    :rtype: str
    """
    return _JS_TEMPLATE.replace("__SHARE_LABEL__", json.dumps(label, ensure_ascii=False))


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
    等待时长格式化（与前端 formatDuration 对齐：分钟粒度不出现秒，先四舍五入到整数秒、再向上取整到分钟）。
    :param seconds: 等待秒数（None=未回复）
    :type seconds: Optional[float]
    :return: 如 "<1分钟" / "17分钟" / "1时2分" / "未回复"
    :rtype: str
    """
    if seconds is None:
        return "未回复"
    total = int(round(float(seconds)))
    if total < 60:
        return "<1分钟"
    minutes = (total + 59) // 60
    if minutes < 60:
        return f"{minutes}分钟"
    return f"{minutes // 60}时{minutes % 60}分"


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
    HTML 属性上下文转义（含引号转义，防属性逃逸；仅用于 title/data-* 等属性值）。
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
    :param cols: 列数样式类（cols-3 / cols-4 / cols-5）
    :type cols: str
    :param stats: 统计卡 HTML 列表
    :type stats: List[str]
    :return: 网格 HTML
    :rtype: str
    """
    return f'<div class="stat-grid {cols}">' + "".join(stats) + "</div>"


def _table(
    headers: List[str],
    rows: List[List[str]],
    wrap_cols: Optional[List[int]] = None,
    row_attrs: Optional[List[Dict[str, Any]]] = None,
    block: bool = False,
    extra_class: str = "",
) -> str:
    """
    渲染表格（对应 n-data-table size=small；行内容应为已构建的 HTML 片段，文本值须先经 _esc）。

    行属性（row_attrs）用于筛选控制器的 data-* 维度标记；单格行自动跨全列（需求清单组标题行）。

    :param headers: 表头文本列表（内部转义）
    :type headers: List[str]
    :param rows: 行列表，每行为单元格 HTML 列表
    :type rows: List[List[str]]
    :param wrap_cols: 允许换行的列下标（长文本列，如问题/说明）
    :type wrap_cols: Optional[List[int]]
    :param row_attrs: 与 rows 平行的行属性字典列表（属性值经 _esc_attr）
    :type row_attrs: Optional[List[Dict[str, Any]]]
    :param block: 是否标记为可整块隐藏的表格（筛选后全空时连同前邻小节标题隐藏）
    :type block: bool
    :param extra_class: 附加表格样式类（如 req-tbl）
    :type extra_class: str
    :return: 表格 HTML（外层带横向滚动容器）
    :rtype: str
    """
    wrap = set(wrap_cols or [])
    head_cells = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body_rows = []
    for idx, row in enumerate(rows):
        if len(row) == 1 and len(headers) > 1:
            cells = f'<td colspan="{len(headers)}">{row[0]}</td>'
        else:
            td_parts = []
            for c, cell in enumerate(row):
                td_parts.append(f'<td class="wrap">{cell}</td>' if c in wrap else f"<td>{cell}</td>")
            cells = "".join(td_parts)
        attrs = row_attrs[idx] if row_attrs and idx < len(row_attrs) else {}
        attr_str = "".join(f' {k}="{_esc_attr(v)}"' for k, v in (attrs or {}).items())
        body_rows.append(f"<tr{attr_str}>{cells}</tr>")
    body = "".join(body_rows)
    block_attr = ' data-block="1"' if block else ""
    tbl_cls = f"tbl {extra_class}".strip()
    return (
        f'<div class="tbl-wrap"{block_attr}><table class="{tbl_cls}">'
        f"<thead><tr>{head_cells}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _toolbar_html(
    section_key: str,
    dims: Optional[List[Dict[str, Any]]] = None,
    placeholder: str = "搜索…",
) -> str:
    """
    渲染栏目筛选工具条（chips / 下拉 + 搜索框 + 结果计数，供页面 JS 控制器按 data-* 绑定）。

    :param section_key: 栏目键（写入计数目标 data-count）
    :type section_key: str
    :param dims: 筛选维度列表，每项含 label / dim / style（chips|select）/ options=[(标签, 值)]
    :type dims: Optional[List[Dict[str, Any]]]
    :param placeholder: 搜索框占位文案
    :type placeholder: str
    :return: 工具条 HTML
    :rtype: str
    """
    parts: List[str] = ['<div class="toolbar">']
    for dim in dims or []:
        parts.append(f'<span class="tb-label">{_esc(dim["label"])}：</span>')
        options: List[Tuple[str, str]] = dim.get("options") or []
        if dim.get("style") == "chips":
            parts.append(f'<div class="chips" data-dim="{_esc_attr(dim["dim"])}">')
            parts.append('<button class="chip active" type="button" data-val="__ALL__">全部</button>')
            for label, value in options:
                parts.append(f'<button class="chip" type="button" data-val="{_esc_attr(value)}">{_esc(label)}</button>')
            parts.append("</div>")
        else:
            parts.append(f'<select class="tb-select" data-dim="{_esc_attr(dim["dim"])}">')
            parts.append('<option value="__ALL__">全部</option>')
            for label, value in options:
                parts.append(f'<option value="{_esc_attr(value)}">{_esc(label)}</option>')
            parts.append("</select>")
    parts.append(f'<input class="tb-search" type="search" data-role="search" placeholder="{_esc_attr(placeholder)}">')
    parts.append(f'<span class="tb-count" data-count="{_esc_attr(section_key)}"></span>')
    parts.append("</div>")
    return "".join(parts)


def _cn_number(index: int) -> str:
    """
    栏目序号转中文数字（编号随实际渲染栏目连续重排）。
    :param index: 1 起的栏目序号
    :type index: int
    :return: 中文数字（超界回退阿拉伯数字）
    :rtype: str
    """
    if 1 <= index <= len(_CN_NUMERALS):
        return _CN_NUMERALS[index - 1]
    return str(index)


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


def _section_shell(key: str, title: str, body_html: str, active: bool = False, page_size: int = 0) -> str:
    """
    渲染栏目区块外壳：标题行 + 栏目级导出按钮 + 内容体（active 标记当前选中栏目）。

    :param key: 栏目键（DOM id 为 sec-{key}，data-key 供 JS 控制器注册）
    :type key: str
    :param title: 栏目标题（含序号，内部转义）
    :type title: str
    :param body_html: 区块内容 HTML
    :type body_html: str
    :param active: 是否默认选中（仅第一个渲染栏目为 True）
    :type active: bool
    :param page_size: 客户端分页每页条数（>0 时启用分页，当前仅超时会话清单）
    :type page_size: int
    :return: 区块 HTML
    :rtype: str
    """
    sec_cls = "sec active" if active else "sec"
    page_attr = f' data-page-size="{page_size}"' if page_size > 0 else ""
    return (
        f'<section class="{sec_cls}" id="sec-{_esc_attr(key)}" data-key="{_esc_attr(key)}"{page_attr}>'
        '<div class="sec-head">'
        f'<span class="sec-title">{_esc(title)}</span>'
        f'<button class="exp-btn" type="button" data-export="{_esc_attr(key)}" '
        'title="导出本栏目数据为 CSV（Excel 可直接打开）">导出</button>'
        "</div>"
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
    一览图 KPI：8 个统计卡 + 回复时长分桶分布表（与页面模块一对齐）。
    :param data: overview_json
    :type data: Dict[str, Any]
    :param monthly: 是否月报（该栏目无筛选维度，参数保持注册表签名一致）
    :type monthly: bool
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


def _timeout_status(item: Dict[str, Any]) -> str:
    """
    超时清单行状态维度值（供筛选控制器）：未回复 unanswered / 超时 timeout / 正常回复 normal。
    :param item: 清单事件字典
    :type item: Dict[str, Any]
    :return: 状态维度值
    :rtype: str
    """
    is_timeout = item.get("is_timeout")
    if is_timeout is None:
        return "unanswered"
    return "timeout" if is_timeout else "normal"


def _section_timeout(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    超时会话清单：状态/关键字筛选 + 客户端分页（50/页）+ 结果计数 + 全量表格 + CSV 导出按钮（外壳提供）。
    :param data: {"items": 事件列表, "total": 总数, "truncated": 是否截断, "scope_note": 口径说明（月报）}
    :type data: Dict[str, Any]
    :param monthly: 是否月报（月报带 scope_note 口径说明）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    rows: List[List[str]] = []
    row_attrs: List[Dict[str, Any]] = []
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
        row_attrs.append({"data-status": _timeout_status(item)})
    parts: List[str] = []
    if data.get("scope_note"):
        # 月报口径说明（日报不带该字段，渲染行为不变）
        parts.append(f'<p class="hint">{_esc(data.get("scope_note"))}</p>')
    status_dim = {
        "label": "状态",
        "dim": "status",
        "style": "select",
        "options": [("仅超时", "timeout"), ("仅未回复", "unanswered")],
    }
    parts.append(_toolbar_html("timeout", [status_dim], "搜索客户 / 群名 / 问题…"))
    parts.append(
        _table(
            ["群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时"],
            rows,
            wrap_cols=[2],
            row_attrs=row_attrs,
        )
    )
    parts.append('<div class="pager" data-pager></div>')
    if data.get("truncated"):
        parts.append(f'<p class="hint">共 {data.get("total", 0)} 条，仅展示前 {len(rows)} 条</p>')
    return "".join(parts)


def _staff_rows(staffs: List[Dict[str, Any]], dept_name: str) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    """
    独占组员工表行构建（与页面 exclusiveColumns 对齐），行带 data-dept 供部门筛选。
    :param staffs: 员工统计项列表
    :type staffs: List[Dict[str, Any]]
    :param dept_name: 所属部门名（筛选维度值）
    :type dept_name: str
    :return: (表格行列表, 行属性列表)
    :rtype: Tuple[List[List[str]], List[Dict[str, Any]]]
    """
    rows = [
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
    attrs = [{"data-dept": dept_name} for _ in staffs]
    return rows, attrs


def _staff_dept_options(data: Dict[str, Any]) -> List[Tuple[str, str]]:
    """
    员工时效部门筛选选项（独占轨部门名，去重保序）。
    :param data: staff_snapshot_json
    :type data: Dict[str, Any]
    :return: [(标签, 值)] 列表
    :rtype: List[Tuple[str, str]]
    """
    names: List[str] = []
    for dept in (data.get("exclusive") or {}).get("departments") or []:
        name = dept.get("department_name") or "未命名部门"
        if name not in names:
            names.append(name)
    return [(n, n) for n in names]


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
    员工时效分布（独占 / 共享双轨）：覆盖统计卡、部门表、共享团队卡、个人首响贡献、
    分桶矩阵、未匹配回复人（与页面对齐，P50/P90 以 title 提示）；支持部门筛选 + 员工搜索。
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
    staff_dept_dim = {"label": "部门", "dim": "dept", "style": "select", "options": _staff_dept_options(data)}
    parts.append(_toolbar_html("staff", [staff_dept_dim], "搜索员工 / 企微id…"))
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
        dept_name = dept.get("department_name") or "未命名部门"
        rows, attrs = _staff_rows(staffs, dept_name)
        dept_tables.append(_dept_title(dept_name))
        dept_tables.append(_table(_exclusive_headers(monthly), rows, row_attrs=attrs, block=True))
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
        parts.append(_table(_shared_headers(monthly), contrib_rows, block=True))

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
                block=True,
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
                block=True,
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
        parts.append(_table(_unmatched_headers(monthly), unmatched_rows, block=True))
    return "".join(parts)


def _group_reply_rows(
    items: List[Dict[str, Any]],
    dept_dim: bool = True,
) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    """
    员工群回复统计项转表格行（组内行序保持接口返回的回复量(群)降序），行带 data-dept 供部门筛选。
    :param items: 统计项列表
    :type items: List[Dict[str, Any]]
    :param dept_dim: 是否输出 data-dept 行属性（历史无部门数据回退单表时不输出，避免页面出现隐藏的部门字样）
    :type dept_dim: bool
    :return: (表格行列表, 行属性列表)
    :rtype: Tuple[List[List[str]], List[Dict[str, Any]]]
    """
    rows = [
        [
            _esc(i.get("responder_wx_user_id")),
            _esc(i.get("staff_name")),
            _esc(i.get("replied_room_count", 0)),
            _esc(i.get("message_count", 0)),
        ]
        for i in items
    ]
    if not dept_dim:
        return rows, [{} for _ in items]

    def _dept_of(i: Dict[str, Any]) -> str:
        """统计项部门维度值（无部门信息归「未分配部门」）。"""
        if i.get("department_id") is None:
            return "未分配部门"
        return i.get("department_name") or "未命名部门"

    attrs = [{"data-dept": _dept_of(i)} for i in items]
    return rows, attrs


def _group_reply_dept_options(items: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """
    群回复统计部门筛选选项（部门名去重保序，「未分配部门」置末；仅分组模式调用）。
    :param items: 统计项列表
    :type items: List[Dict[str, Any]]
    :return: [(标签, 值)] 列表
    :rtype: List[Tuple[str, str]]
    """
    names: List[str] = []
    for i in items:
        name = (i.get("department_name") or "未命名部门") if i.get("department_id") is not None else "未分配部门"
        if name not in names:
            names.append(name)
    if "未分配部门" in names:
        names.remove("未分配部门")
        names.append("未分配部门")
    return [(n, n) for n in names]


def _section_group_reply(items: List[Dict[str, Any]], monthly: bool = False) -> str:
    """
    员工群回复统计（全群口径，纯消息口径：发送过消息即计入）：按部门分表展示 + 部门筛选 + 搜索，
    分组规则与前端一致——存在任一部门id非空的项即进入分组模式（部门id升序，部门名空回退"未命名部门"），
    部门为空的项归入末尾「未分配部门」表；全部无部门信息（历史数据）回退单张总表。
    :param items: 统计项列表
    :type items: List[Dict[str, Any]]
    :param monthly: 是否月报（True 时回复量列采用群·日口径并附口径注记）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    grouped_mode = any(i.get("department_id") is not None for i in items)
    dept_dims = (
        [{"label": "部门", "dim": "dept", "style": "select", "options": _group_reply_dept_options(items)}]
        if grouped_mode
        else []
    )
    toolbar = _toolbar_html("group_reply", dept_dims, "搜索员工 / 企微id…")

    if not grouped_mode:
        rows, attrs = _group_reply_rows(items, dept_dim=False)
        table = _table(_group_reply_headers(monthly), rows, row_attrs=attrs, block=True)
        if monthly:
            return f'<p class="hint">{_esc(_GROUP_REPLY_SCOPE_NOTE_MONTHLY)}</p>{toolbar}{table}'
        return toolbar + table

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
    parts.append(toolbar)
    for department_id in sorted(grouped):
        entry = grouped[department_id]
        rows, attrs = _group_reply_rows(entry["items"])
        parts.append(_dept_title(entry["department_name"] or "未命名部门"))
        parts.append(_table(_group_reply_headers(monthly), rows, row_attrs=attrs, block=True))
    if unassigned:
        rows, attrs = _group_reply_rows(unassigned)
        parts.append(_dept_title("未分配部门"))
        parts.append(_table(_group_reply_headers(monthly), rows, row_attrs=attrs, block=True))
    return "".join(parts)


def _section_behavior(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    行为数据：统计卡 + 发言时段分布标签（与页面对齐）。
    :param data: behavior_analysis_json
    :type data: Dict[str, Any]
    :param monthly: 是否月报（保持注册表签名一致）
    :type monthly: bool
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


def _requirement_customers_html(customers: List[Dict[str, Any]]) -> str:
    """
    需求项来源客户标签组：客户名可点击（data-cust），hover title 展示企微群名（跳转超时清单筛选）。
    :param customers: 来源客户列表（customer_name/customer_wx_user_id/roomid/room_name）
    :type customers: List[Dict[str, Any]]
    :return: 客户标签 HTML（空列表返回 "-"）
    :rtype: str
    """
    tags = []
    for c in customers:
        name = c.get("customer_name") or c.get("customer_wx_user_id") or ""
        if not name:
            continue
        room = c.get("room_name") or c.get("roomid") or "-"
        tags.append(
            f'<span class="cust-tag" data-cust="{_esc_attr(name)}" title="{_esc_attr("企微群：" + room)}">'
            f"{_esc(name)}</span>"
        )
    return "".join(tags) if tags else "-"


def _section_requirement(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    需求分析清单：统计卡（组数/需求项/P1/涉及客户）+ 优先级口径提示条 + 组/优先级/模块 chips
    + 关键字搜索 + 按组分块表（组标题行 + 明细行，客户名可点击跳转超时清单筛选）。
    :param data: requirement_analysis_json（{"groups": [...], "summary": {...}}）
    :type data: Dict[str, Any]
    :param monthly: 是否月报（月报不产出该栏目，参数保持注册表签名一致）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    groups = data.get("groups") or []
    summary = data.get("summary") or {}
    parts: List[str] = [
        _stat_grid(
            "cols-4",
            [
                _stat("组数", summary.get("group_count", len(groups))),
                _stat("需求项", summary.get("item_count", 0)),
                _stat("P1 需求", summary.get("p1_count", 0)),
                _stat("涉及客户", summary.get("customer_count", 0)),
            ],
        ),
        '<div class="tip-bar">优先级口径：<b>P1</b> 影响业务主流程 / 多客户高频；<b>P2</b> 影响效率或体验；'
        "<b>P3</b> 单客户 / 低频。点击客户名可跳转<b>超时会话清单</b>并按该客户筛选。</div>",
    ]
    group_names = [g.get("group_name") or "待定" for g in groups]
    module_names = sorted(
        {
            (it.get("module") or "").strip()
            for g in groups
            for it in (g.get("items") or [])
            if (it.get("module") or "").strip()
        }
    )
    dims: List[Dict[str, Any]] = [
        {"label": "组", "dim": "group", "style": "chips", "options": [(n, n) for n in group_names]},
        {"label": "优先级", "dim": "priority", "style": "chips", "options": [("P1", "P1"), ("P2", "P2"), ("P3", "P3")]},
    ]
    if module_names:
        dims.append({"label": "模块", "dim": "module", "style": "chips", "options": [(m, m) for m in module_names]})
    parts.append(_toolbar_html("requirement", dims, "搜索问题 / 需求 / 客户名…"))

    rows: List[List[str]] = []
    row_attrs: List[Dict[str, Any]] = []
    for g in groups:
        gname = g.get("group_name") or "待定"
        rows.append([_esc(gname)])
        row_attrs.append({"class": "group-row", "data-group": gname})
        for it in g.get("items") or []:
            priority = str(it.get("priority") or "P3")
            module = (it.get("module") or "").strip()
            rows.append(
                [
                    _esc(it.get("issue_summary")),
                    _esc(it.get("requirement")),
                    f'<span class="prio prio-{html.escape(priority.lower(), quote=True)}">{_esc(priority)}</span>',
                    _esc(module) if module else "-",
                    _requirement_customers_html(it.get("customers") or []),
                ]
            )
            attrs: Dict[str, Any] = {"data-group": gname, "data-priority": priority}
            if module:
                attrs["data-module"] = module
            row_attrs.append(attrs)
    parts.append(
        _table(
            ["客户问题汇总", "提炼需求", "优先级", "模块", "来源客户"],
            rows,
            wrap_cols=[0, 1, 4],
            row_attrs=row_attrs,
            extra_class="req-tbl",
        )
    )
    return "".join(parts)


def _section_demand(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    诉求内容分析（2026-09 恢复）：统计卡（组数/诉求项/未绑定）+ 主题分布与高频问题摘要
    + 组别/诉求分类 chips + 按组别分块表（组标题行 + 明细行，未绑定组置底）。

    :param data: 组别分组后的 demand 载荷（groups/topics/top_questions/summary）
    :type data: Dict[str, Any]
    :param monthly: 是否月报（月报不产出该栏目，参数保持注册表签名一致）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    groups = data.get("groups") or []
    summary = data.get("summary") or {}
    category_tag_kinds = {
        "consultation": "info",
        "feedback": "warning",
        "complaint": "error",
        "suggestion": "success",
        "order": "info",
        "irrelevant": "default",
    }
    parts: List[str] = [
        _stat_grid(
            "cols-3",
            [
                _stat("组数", summary.get("group_count", len(groups))),
                _stat("诉求项", summary.get("item_count", 0)),
                _stat("未绑定诉求", summary.get("unbound_count", 0), tip="来源群未绑定负责人或负责人无部门"),
            ],
        )
    ]
    # 辅助摘要：主题分布 / 高频问题（有内容才渲染）
    topics = data.get("topics") or []
    top_questions = data.get("top_questions") or []
    if topics:
        parts.append(_sub_title("主题分布"))
        topic_rows = [
            [_esc(t.get("topic")), str(t.get("count", 0)), _esc(t.get("sample_question")) or "-"] for t in topics
        ]
        parts.append(_table(["主题", "近似次数", "代表问题"], topic_rows, wrap_cols=[2]))
    if top_questions:
        parts.append(_sub_title("高频问题"))
        question_rows = [[_esc(q.get("question")), str(q.get("count", 0))] for q in top_questions]
        parts.append(_table(["问题", "次数"], question_rows))

    group_names = [g.get("group_name") or "未绑定" for g in groups]
    category_options = sorted(
        {
            (str(it.get("category_label") or it.get("category") or ""), str(it.get("category") or ""))
            for g in groups
            for it in (g.get("items") or [])
            if (it.get("category") or "").strip()
        }
    )
    dims: List[Dict[str, Any]] = [
        {"label": "组别", "dim": "group", "style": "chips", "options": [(n, n) for n in group_names]},
        {"label": "诉求分类", "dim": "category", "style": "chips", "options": category_options},
    ]
    parts.append(_sub_title("诉求明细（按群绑定负责人所属组别）"))
    parts.append(_toolbar_html("demand", dims, "搜索标题 / 说明 / 客户名…"))

    rows: List[List[str]] = []
    row_attrs: List[Dict[str, Any]] = []
    for g in groups:
        gname = g.get("group_name") or "未绑定"
        rows.append([_esc(gname)])
        row_attrs.append({"class": "group-row", "data-group": gname})
        for it in g.get("items") or []:
            category = str(it.get("category") or "")
            category_label = str(it.get("category_label") or category or "-")
            kind = category_tag_kinds.get(category, "default")
            customer = it.get("customer_name") or "-"
            room = it.get("room_name") or it.get("roomid") or "-"
            rows.append(
                [
                    _tag(category_label, kind),
                    _esc(it.get("title")),
                    _esc(it.get("detail")) or "-",
                    f'{_esc(customer)}<span class="room-sub">（{_esc(room)}）</span>',
                ]
            )
            row_attrs.append({"data-group": gname, "data-category": category})
    parts.append(
        _table(
            ["诉求分类", "诉求标题", "说明", "来源客户"],
            rows,
            wrap_cols=[1, 2, 3],
            row_attrs=row_attrs,
            extra_class="demand-tbl",
        )
    )
    return "".join(parts)


def _section_service(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    服务效果分析：解决率进度条 + 闭环统计 + 话术短板 + 问题表（类型筛选 + 搜索）。
    :param data: service_quality_json
    :type data: Dict[str, Any]
    :param monthly: 是否月报（保持注册表签名一致）
    :type monthly: bool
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
        ),
        _toolbar_html(
            "service",
            [{"label": "类型", "dim": "cat", "style": "select", "options": list(_SERVICE_CATS.items())}],
            "搜索描述 / 员工…",
        ),
    ]
    shortcomings = data.get("script_shortcomings") or []
    if shortcomings:
        parts.append(_sub_title("话术短板"))
        parts.append('<ul class="dot-list">' + "".join(f"<li>{_esc(s)}</li>" for s in shortcomings) + "</ul>")
    issues = data.get("issues") or []
    if issues:
        issue_rows = []
        issue_attrs: List[Dict[str, Any]] = []
        for i in issues:
            category = i.get("category") or ""
            issue_rows.append(
                [
                    _esc(_SERVICE_CATS.get(category, category or "-")),
                    _esc(i.get("description")),
                    _esc(i.get("staff_name")),
                ]
            )
            issue_attrs.append({"data-cat": category})
        parts.append(_sub_title("服务质量问题"))
        parts.append(_table(["类别", "描述", "员工"], issue_rows, wrap_cols=[1], row_attrs=issue_attrs))
    return "".join(parts)


def _section_product(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    产品/活动问题表（类型筛选 + 搜索；客户列保留追溯）。
    :param data: product_issues_json
    :type data: Dict[str, Any]
    :param monthly: 是否月报（保持注册表签名一致）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    rows: List[List[str]] = []
    row_attrs: List[Dict[str, Any]] = []
    for p in data.get("items") or []:
        severity = p.get("severity") or "-"
        kind = p.get("kind") or ""
        rows.append(
            [
                _tag(_PRODUCT_KINDS.get(kind, kind or "-")),
                _esc(p.get("title")),
                _esc(p.get("detail")),
                _tag(severity, _SEVERITY_KINDS.get(severity, "default")),
                _esc(p.get("customer_name") or p.get("customer_wx_user_id")),
                _esc(p.get("room_name") or p.get("roomid")),
            ]
        )
        row_attrs.append({"data-cat": kind})
    return _toolbar_html(
        "product",
        [{"label": "类型", "dim": "cat", "style": "select", "options": list(_PRODUCT_KINDS.items())}],
        "搜索问题 / 建议 / 客户…",
    ) + _table(["类别", "问题", "建议", "严重度", "客户", "群"], rows, wrap_cols=[1, 2], row_attrs=row_attrs)


def _section_volume(items: List[Dict[str, Any]], monthly: bool = False) -> str:
    """
    客户咨询量 TOP：排名/客户/咨询回合数（关键字搜索）。
    :param items: 咨询量统计项列表
    :type items: List[Dict[str, Any]]
    :param monthly: 是否月报（保持注册表签名一致）
    :type monthly: bool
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
    return _toolbar_html("volume", None, "搜索客户名…") + _table(["排名", "客户", "咨询回合数"], rows)


# 五段点评（键 → 标签 / 标签样式；口径与 WorkBuddy CSM 日报原型一致）
_MINUTES_COMMENT_META = (
    ("problem_solution", "问题/方案", "mc-ps"),
    ("today_work", "当日工作", "mc-work"),
    ("boss_view", "老板视角", "mc-boss"),
    ("anomaly", "异常", "mc-anomaly"),
    ("tip", "提示", "mc-tip"),
)

# 纪要原文重组的节标题（与分节解析口径一致）
_MINUTES_ORIGINAL_SECTIONS = (
    ("base_info", "一、基本信息"),
    ("today_work", "二、今日重点工作内容"),
    ("issues", "三、客户问题及方案"),
    ("tomorrow_plan", "四、明日计划"),
)


def _minutes_original_text(item: Dict[str, Any]) -> str:
    """
    按分节标题重组纪要原文（逐字保留节内文本；空节跳过）。

    :param item: 纪要条目（base_info/today_work/issues/tomorrow_plan）
    :type item: Dict[str, Any]
    :return: 重组后的原文文本
    :rtype: str
    """
    blocks: List[str] = []
    for key, header in _MINUTES_ORIGINAL_SECTIONS:
        text = str(item.get(key) or "").strip()
        if text:
            blocks.append(f"{header}\n{text}")
    return "\n\n".join(blocks)


def _minutes_card(group: Dict[str, Any], member: Dict[str, Any], item: Dict[str, Any]) -> str:
    """
    渲染单条纪要卡片：类型标签 + 姓名（所属组）+ 基本信息要点 + 五段点评 + 折叠原文。

    :param group: 实施组分块（group_name）
    :type group: Dict[str, Any]
    :param member: 组内成员（staff_name）
    :type member: Dict[str, Any]
    :param item: 纪要条目（type/type_label/comment/dedup/msgtime/分节文本）
    :type item: Dict[str, Any]
    :return: 卡片 HTML
    :rtype: str
    """
    type_label = item.get("type_label") or item.get("type") or "-"
    type_kind = "success" if item.get("type") == "visit" else "info"
    staff_name = member.get("staff_name") or item.get("staff_name") or "-"
    group_name = group.get("group_name") or "-"
    dedup_tag = '<span class="min-dedup">当日重复，已合并</span>' if item.get("dedup") else ""
    parts = [
        f'<div class="min-card" data-type="{_esc_attr(item.get("type") or "")}">',
        '<div class="min-head">',
        _tag(type_label, type_kind),
        f'<span class="min-name">{_esc(staff_name)}（{_esc(group_name)}）</span>',
        f'<span class="min-time">{_esc(_fmt_msgtime(item.get("msgtime")))}</span>',
        dedup_tag,
        "</div>",
    ]
    base_info = str(item.get("base_info") or "").strip()
    if base_info:
        parts.append(f'<div class="min-base">{_esc(base_info)}</div>')
    comment = item.get("comment")
    if isinstance(comment, dict):
        for key, label, cls in _MINUTES_COMMENT_META:
            text = str(comment.get(key) or "").strip()
            if not text:
                continue
            parts.append(
                f'<div class="mc-row"><span class="mc-tag {cls}">{_esc(label)}</span>'
                f'<span class="mc-text">{_esc(text)}</span></div>'
            )
    original = _minutes_original_text(item)
    if original:
        parts.append(
            '<details class="min-original"><summary>纪要正文（原文逐字，点击展开）</summary>'
            f"<pre>{_esc(original)}</pre></details>"
        )
    parts.append("</div>")
    return "".join(parts)


def _minutes_group_block(group: Dict[str, Any], zero_members: List[Dict[str, Any]], first: bool) -> str:
    """
    渲染单个实施组折叠块：组头（组名 + 组内提交/条数/未提交统计）+ 组内纪要卡片网格。

    仅首组默认展开（open），其余折叠，点击组头切换（详见页面 JS 筛选联动）。

    :param group: 实施组分块（group_id/group_name/members）
    :type group: Dict[str, Any]
    :param zero_members: 全栏目零纪要成员清单（按组归属过滤）
    :type zero_members: List[Dict[str, Any]]
    :param first: 是否第一个组块（默认展开）
    :type first: bool
    :return: 组块 HTML
    :rtype: str
    """
    members = group.get("members") or []
    items = [item for member in members for item in (member.get("items") or [])]
    impl_count = sum(1 for item in items if item.get("type") != "visit")
    visit_count = sum(1 for item in items if item.get("type") == "visit")
    group_id = group.get("group_id")
    if group_id is not None:
        group_zeros = [z for z in zero_members if z.get("group_id") == group_id]
    else:
        group_zeros = [z for z in zero_members if z.get("group_name") == group.get("group_name")]
    zero_part = f' · <span class="mg-zero">未提交 {len(group_zeros)} 人</span>' if group_zeros else ""
    cards = [_minutes_card(group, member, item) for member in members for item in (member.get("items") or [])]
    open_attr = " open" if first else ""
    return (
        f'<details class="min-group"{open_attr}><summary>'
        f'<span class="mg-name">{_esc(group.get("group_name") or "-")}</span>'
        f'<span class="mg-meta">提交 {len(members)} 人 · 实施 {impl_count} 条 · 回访 {visit_count} 条{zero_part}</span>'
        "</summary>"
        '<div class="minutes-cards">' + "".join(cards) + "</div></details>"
    )


def _section_minutes(data: Dict[str, Any], monthly: bool = False) -> str:
    """
    实施/回访纪要：指标卡（实施数/回访数/参与人数/零纪要人数）+ 蓝底提交情况汇总条
    + 类型/关键字筛选工具条 + 按实施组折叠的纪要卡片流（默认仅首组展开）。

    月报条目无点评（数据侧 comment=None，渲染自动省略点评块）。

    :param data: minutes_json（{"stats": {...}, "groups": [...]}）
    :type data: Dict[str, Any]
    :param monthly: 是否月报（零纪要口径标签差异）
    :type monthly: bool
    :return: 区块内容 HTML
    :rtype: str
    """
    stats = data.get("stats") or {}
    zero_members = stats.get("zero_submission_members") or []
    parts = [
        _stat_grid(
            "cols-4",
            [
                _stat("实施纪要数", stats.get("impl_count", 0)),
                _stat("回访纪要数", stats.get("visit_count", 0)),
                _stat("参与人数", stats.get("member_count", 0)),
                _stat("零纪要人数" if monthly else "当日零纪要人数", len(zero_members)),
            ],
        )
    ]
    if zero_members:
        names = "、".join(
            f"{_esc(z.get('staff_name') or z.get('wx_user_id') or '-')}（{_esc(z.get('group_name') or '-')}）"
            for z in zero_members
        )
        period = "当月" if monthly else "当日"
        parts.append(
            '<div class="minutes-summary">'
            f'<span class="ms-title">{period}纪要提交情况：</span>'
            f"已提交 {_esc(stats.get('member_count', 0))} 人；"
            f'<span class="ms-zero">未提交 {len(zero_members)} 人：{names}</span>'
            "</div>"
        )
    parts.append(
        _toolbar_html(
            "minutes",
            [
                {
                    "label": "类型",
                    "dim": "type",
                    "style": "chips",
                    "options": [("实施纪要", "implementation"), ("回访纪要", "visit")],
                }
            ],
            "搜索姓名 / 客户 / 正文…",
        )
    )
    groups_with_cards = [g for g in (data.get("groups") or []) if g.get("members")]
    if groups_with_cards:
        parts.append(
            "".join(
                _minutes_group_block(group, zero_members, first=(i == 0)) for i, group in enumerate(groups_with_cards)
            )
        )
    return "".join(parts)


# 模块渲染注册表：(context.modules 键, 栏目基础标题, 渲染函数)，顺序与页面栏目一致；
# 编号在渲染时按实际渲染的栏目连续重排（日报十栏一~十，月报七栏一~七）
_SECTION_RENDERERS = [
    ("overview", "一览图 KPI", _section_overview),
    ("staff", "员工时效分布（独占 / 共享双轨）", _section_staff),
    ("group_reply", "员工群回复统计（全群口径）", _section_group_reply),
    ("timeout", "超时会话清单（按超时阈值）", _section_timeout),
    ("behavior", "行为数据", _section_behavior),
    ("requirement", "需求分析清单", _section_requirement),
    ("demand", "诉求内容分析", _section_demand),
    ("service", "服务效果分析", _section_service),
    ("product", "产品 / 活动问题", _section_product),
    ("volume", "客户咨询量 TOP", _section_volume),
    ("minutes", "实施 / 回访纪要", _section_minutes),
]


def render_share_html(context: Dict[str, Any]) -> str:
    """
    把分享上下文渲染为完整自包含 HTML 页面（左侧栏目导航 + 内容区切换，免登录可直开）。

    空模块（None）整块省略（含导航项）；全部为空时渲染空态提示（无导航）。
    默认选中第一个渲染栏目；栏目切换/筛选/分页/CSV 导出由内嵌原生 JS 驱动。

    :param context: {"report_date": str, "slot_label": str, "monthly": bool, "modules": {模块键: 数据或 None}}
    :type context: Dict[str, Any]
    :return: 完整 HTML 文档字符串
    :rtype: str
    """
    report_date = _esc(context.get("report_date"))
    slot_label = _esc(context.get("slot_label"))
    monthly = bool(context.get("monthly"))
    modules = context.get("modules") or {}

    rendered: List[Dict[str, str]] = []
    for key, base_title, renderer in _SECTION_RENDERERS:
        data = modules.get(key)
        if not data:
            continue
        body = renderer(data, monthly)
        if not body:
            continue
        index = len(rendered) + 1
        rendered.append(
            {
                "key": key,
                "title": f"{_cn_number(index)}、{base_title}",
                "body": body,
            }
        )

    label = f"聊天分析报告_{context.get('report_date')}_{context.get('slot_label')}"
    export_all_tip = "导出全部栏目为 CSV（Excel 可直接打开）"
    export_all_btn = (
        f'<button class="exp-btn" type="button" data-export="all" title="{_esc_attr(export_all_tip)}">导出全部</button>'
        if rendered
        else ""
    )
    head_html = (
        '<div class="page-head">'
        '<button class="nav-toggle" id="navToggle" type="button">☰ 栏目</button>'
        '<div class="head-main">'
        '<div class="page-title">聊天分析报告</div>'
        f'<div class="page-meta"><span>报告日期：{report_date}</span><span class="sep">·</span>'
        f"<span>时段：{slot_label}</span></div>"
        "</div>"
        f"{export_all_btn}"
        "</div>"
    )

    if rendered:
        nav_items = "".join(
            f'<div class="nav-item{" active" if i == 0 else ""}" data-target="{_esc_attr(entry["key"])}">'
            f"{_esc(entry['title'])}</div>"
            for i, entry in enumerate(rendered)
        )
        sections_html = "".join(
            _section_shell(
                entry["key"],
                entry["title"],
                entry["body"],
                active=i == 0,
                page_size=50 if entry["key"] == "timeout" else 0,
            )
            for i, entry in enumerate(rendered)
        )
        body_html = (
            f'<div class="layout"><nav class="side-nav" id="sideNav">'
            f'<div class="nav-close" id="navClose">✕ 收起导航</div>{nav_items}</nav>'
            f'<main class="content">{sections_html}</main></div>'
        )
    else:
        body_html = '<div class="empty">暂无数据</div>'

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
            '<body><div class="report">',
            head_html,
            body_html,
            "</div>",
            '<div class="nav-mask" id="navMask"></div>',
            '<div class="toast" id="toast"></div>',
            f"<script>{_build_js(label)}</script>",
            "</body>",
            "</html>",
        ]
    )
