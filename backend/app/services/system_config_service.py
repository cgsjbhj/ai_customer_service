#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: system_config_service.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 控制中心动态配置服务 — 超时提醒配置项读写（默认回落 + 值域校验）+ 日报超时独立配置
#        （report_timeout.* 键, 与提醒配置完全独立互不影响, spec: chat-reply-timeout-metric）；
#        读侧由周期任务每轮现读（免缓存, 改完即生效）

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.repositories.staff import StaffRepository
from app.repositories.system_config import SystemConfigRepository
from app.services.reply_timeout_rules import PRESET_WHITELIST_WORDS
from app.services.reply_timeout_state import is_placeholder_excerpt

# ── 超时提醒配置键（spec: system-config「超时配置项」） ──
KEY_ENABLED = "reply_timeout.enabled"
KEY_THRESHOLD = "reply_timeout.threshold_seconds"
KEY_ROOM_OVERRIDES = "reply_timeout.room_overrides"
# ── 超时规则与白名单（spec: system-config「超时配置项」v2, change: reply-timeout-rules） ──
KEY_TIMEOUT_RULES = "reply_timeout.rules"
KEY_TIMEOUT_WHITELIST = "reply_timeout.whitelist"
# ── 管理群推送（spec: system-config, change: timeout-admin-group-push） ──
KEY_ADMIN_GROUP = "reply_timeout.admin_group"
# ── 日报超时统计独立配置（spec: chat-reply-timeout-metric「日报超时独立配置」, change: unify-report-timeout-rules）──
# 与提醒键 reply_timeout.* 完全独立：提醒的阈值是催办口径, 日报超时是统计口径, 互不影响
KEY_REPORT_TIMEOUT_THRESHOLD = "report_timeout.threshold_seconds"
KEY_REPORT_TIMEOUT_RULES = "report_timeout.rules"

# ── 报告推送配置键（spec: system-config「报告推送配置项」，console-push-config） ──
KEY_REPORT_PUSH_ENABLED = "report_push.enabled"
KEY_REPORT_PUSH_RECEIVERS = "report_push.receivers"

# 代码内置默认：开关默认关闭（上线安全），阈值 900s（用户锁定口径）
DEFAULT_ENABLED = False
DEFAULT_THRESHOLD_SECONDS = 900
# 阈值值域：下限防误配为 0/负数, 上限与回合 TTL(6h) 联动留 6 倍余量
THRESHOLD_MIN_SECONDS = 60
THRESHOLD_MAX_SECONDS = 3600


@dataclass
class ReplyTimeoutConfig:
    """
    超时提醒生效配置（扫描任务每轮读取）。

    :ivar enabled: 提醒开关
    :ivar threshold_seconds: 超时阈值秒
    """

    enabled: bool
    threshold_seconds: int


@dataclass
class ReportTimeoutConfig:
    """
    日报超时统计生效配置（报告事件构建每轮读取, 与提醒配置相互独立）。

    :ivar threshold_seconds: 全局默认阈值秒（未配置/非法回落 900）
    :ivar rules: 分人分档规则集（与提醒规则同构, 无值班类型/通知对象）
    """

    threshold_seconds: int
    rules: List[Any]


def _validate_rule_shape(rule: Dict[str, Any], *, allow_duty: bool, allow_notify: bool) -> List[str]:
    """
    校验单条超时规则的结构字段（类型/名称/阈值/范围绑定/生效时段/人员集合）。

    提醒规则与日报超时规则共用（spec: reply-timeout-rules「范围字段保存校验」；
    chat-reply-timeout-metric「日报超时独立配置」），任一字段非法即抛业务异常整体拒绝。

    :param rule: 规则字典
    :type rule: Dict[str, Any]
    :param allow_duty: 是否允许值班类型（提醒允许, 日报超时拒绝）
    :type allow_duty: bool
    :param allow_notify: 是否支持通知对象字段（提醒支持, 日报超时忽略）
    :type allow_notify: bool
    :return: 需在职校验的 wx 账号列表
    :rtype: List[str]
    :raises AppException: 任一字段非法
    """
    all_wx: List[str] = []
    rtype = rule.get("type") or "normal"
    if rtype == "duty" and not allow_duty:
        raise AppException(code=400, message=f"日报超时规则不支持值班类型: {rule.get('name')}", status_code=400)
    if rtype not in ("normal", "duty"):
        raise AppException(code=400, message=f"非法规则类型: {rule.get('name')}", status_code=400)
    threshold = rule.get("threshold_seconds")
    if (
        not isinstance(rule.get("name"), str)
        or not rule.get("name", "").strip()
        or not isinstance(threshold, int)
        or isinstance(threshold, bool)
        or not (THRESHOLD_MIN_SECONDS <= threshold <= THRESHOLD_MAX_SECONDS)
    ):
        raise AppException(
            code=400,
            message=f"非法规则（名称必填/阈值 60-3600 秒即 1-60 分钟）: {rule.get('name')}",
            status_code=400,
        )
    # ── 范围绑定校验（spec: reply-timeout-rules「范围字段保存校验」）──
    room_keywords = rule.get("room_keywords")
    if room_keywords is not None and (
        not isinstance(room_keywords, list) or not all(isinstance(k, str) and k.strip() for k in room_keywords)
    ):
        raise AppException(
            code=400,
            message=f"规则 {rule['name']} 群名关键词非法（需非空字符串数组）",
            status_code=400,
        )
    legacy_keyword = rule.get("room_keyword")
    if legacy_keyword is not None and not isinstance(legacy_keyword, str):
        raise AppException(code=400, message=f"规则 {rule['name']} 群名关键词非法", status_code=400)
    owners = rule.get("owner_wx_ids")
    if owners is not None:
        if not isinstance(owners, list) or not all(isinstance(x, str) and x.strip() for x in owners):
            raise AppException(code=400, message=f"规则 {rule['name']} 群负责人集合非法", status_code=400)
        all_wx.extend(owners)
    schedule = rule.get("schedule")
    if schedule is not None:
        weekdays = schedule.get("weekdays")
        if (
            not isinstance(weekdays, list)
            or not weekdays
            or not all(isinstance(w, int) and not isinstance(w, bool) and 1 <= w <= 7 for w in weekdays)
        ):
            raise AppException(code=400, message=f"规则 {rule['name']} 生效时段星期非法（1-7 多选）", status_code=400)
        start = str(schedule.get("start", "") or "")
        end = str(schedule.get("end", "") or "")
        if bool(start) != bool(end):
            raise AppException(code=400, message=f"规则 {rule['name']} 起止时间需成对配置", status_code=400)
        for text in (start, end):
            parts = text.split(":")
            ok = len(parts) == 2 and all(p.isdigit() for p in parts)
            if ok:
                ok = int(parts[0]) <= 23 and int(parts[1]) <= 59
            if text and not ok:
                raise AppException(code=400, message=f"规则 {rule['name']} 起止时间需为合法 HH:MM", status_code=400)
    if rtype == "duty":
        notify = rule.get("notify_wx_ids")
        if not isinstance(notify, list) or not notify or not all(isinstance(x, str) and x.strip() for x in notify):
            raise AppException(code=400, message=f"值班规则 {rule['name']} 值班对象集合必填", status_code=400)
        all_wx.extend(notify)
        return all_wx
    staff = rule.get("staff_wx_ids")
    if not isinstance(staff, list) or not staff or not all(isinstance(x, str) and x.strip() for x in staff):
        raise AppException(code=400, message=f"规则 {rule['name']} 负责人集合非法", status_code=400)
    all_wx.extend(staff)
    if allow_notify:
        notify = rule.get("notify_wx_ids")
        if notify is not None:
            if not isinstance(notify, list) or not all(isinstance(x, str) and x.strip() for x in notify):
                raise AppException(code=400, message=f"规则 {rule['name']} 通知对象非法", status_code=400)
            all_wx.extend(notify)
    return all_wx


def _normalize_rule_scope(rule: Dict[str, Any]) -> Dict[str, Any]:
    """
    规则范围绑定归一（spec: reply-timeout-rules「规则范围绑定存储契约」）：
    新旧关键词合并 → strip 去空 → 保序去重 → 仅写 room_keywords,
    并回写 legacy room_keyword=首关键词（旧版本引擎/前端回滚时按首关键词近似命中）。

    :param rule: 原始规则字典
    :type rule: Dict[str, Any]
    :return: 归一后的规则字典（浅拷贝）
    :rtype: Dict[str, Any]
    """
    merged = list(rule.get("room_keywords") or [])
    legacy = str(rule.get("room_keyword", "") or "").strip()
    if legacy:
        merged.append(legacy)
    keywords = [k for k in dict.fromkeys(str(x).strip() for x in merged) if k]
    new_rule = dict(rule)
    new_rule["room_keywords"] = keywords
    new_rule["room_keyword"] = keywords[0] if keywords else ""
    return new_rule


class SystemConfigService:
    """动态配置业务层：键值读写 + 超时配置项的类型化封装与校验。"""

    def __init__(self, db: AsyncSession) -> None:
        self.repo = SystemConfigRepository(db)

    async def get_value(self, key: str, default: Any = None) -> Any:
        """
        读配置值（未配置回落默认）。

        :param key: 配置键
        :type key: str
        :param default: 回落默认值
        :type default: Any
        :return: 配置值或默认值
        :rtype: Any
        """
        return await self.repo.get_value(key, default)

    async def save_value(self, key: str, value: Any, updated_by: Optional[str] = None) -> Any:
        """
        写配置值（JSON 落库, 记录变更人）。

        :param key: 配置键
        :type key: str
        :param value: 配置值
        :type value: Any
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: 写入后的值
        :rtype: Any
        """
        return (
            await self.repo.upsert(key, value, updated_by),
            value,
        )[1]

    async def get_reply_timeout_config(self) -> ReplyTimeoutConfig:
        """
        读超时提醒生效配置（开关 + 阈值, 异常值回落默认）。

        :return: 生效配置
        :rtype: ReplyTimeoutConfig
        """
        enabled = await self.repo.get_value(KEY_ENABLED, DEFAULT_ENABLED)
        threshold = await self.repo.get_value(KEY_THRESHOLD, DEFAULT_THRESHOLD_SECONDS)
        if not isinstance(enabled, bool):
            enabled = DEFAULT_ENABLED
        if not isinstance(threshold, int) or isinstance(threshold, bool):
            threshold = DEFAULT_THRESHOLD_SECONDS
        if not THRESHOLD_MIN_SECONDS <= threshold <= THRESHOLD_MAX_SECONDS:
            threshold = DEFAULT_THRESHOLD_SECONDS
        return ReplyTimeoutConfig(enabled=enabled, threshold_seconds=threshold)

    async def save_reply_timeout(
        self,
        enabled: bool,
        threshold_seconds: int,
        updated_by: Optional[str] = None,
        room_overrides: Optional[Dict[str, int]] = None,
    ) -> ReplyTimeoutConfig:
        """
        写超时提醒配置（值域校验失败抛业务异常, 原值不变）。

        :param enabled: 提醒开关
        :type enabled: bool
        :param threshold_seconds: 超时阈值秒
        :type threshold_seconds: int
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :param room_overrides: 按群阈值覆盖（本期仅预留存储, 扫描不读取）
        :type room_overrides: Optional[Dict[str, int]]
        :return: 生效配置
        :rtype: ReplyTimeoutConfig
        :raises AppException: 阈值越界或开关类型非法
        """
        if not isinstance(enabled, bool):
            raise AppException(code=400, message="开关必须为布尔值", status_code=400)
        if (
            not isinstance(threshold_seconds, int)
            or isinstance(threshold_seconds, bool)
            or not (THRESHOLD_MIN_SECONDS <= threshold_seconds <= THRESHOLD_MAX_SECONDS)
        ):
            raise AppException(
                code=400,
                message=f"阈值需为 {THRESHOLD_MIN_SECONDS}-{THRESHOLD_MAX_SECONDS} 的整数秒（1-60 分钟，按分钟录入）",
                status_code=400,
            )
        await self.repo.upsert(KEY_ENABLED, enabled, updated_by)
        await self.repo.upsert(KEY_THRESHOLD, threshold_seconds, updated_by)
        if room_overrides is not None:
            await self.repo.upsert(KEY_ROOM_OVERRIDES, room_overrides, updated_by)
        return ReplyTimeoutConfig(enabled=enabled, threshold_seconds=threshold_seconds)

    async def get_timeout_rules(self) -> Tuple[List[Any], List[Any]]:
        """
        读超时规则集与自定义白名单（未配置回落空列表 = 无自定义, 全员默认档 + 仅预置词库）。

        :return: (rules, whitelist)
        :rtype: Tuple[List[Any], List[Any]]
        """
        rules = await self.repo.get_value(KEY_TIMEOUT_RULES, [])
        whitelist = await self.repo.get_value(KEY_TIMEOUT_WHITELIST, [])
        if not isinstance(rules, list):
            rules = []
        if not isinstance(whitelist, list):
            whitelist = []
        return rules, whitelist

    async def save_timeout_rules(
        self,
        rules: List[Dict[str, Any]],
        whitelist: List[Dict[str, Any]],
        updated_by: Optional[str] = None,
    ) -> Tuple[List[Any], List[Any]]:
        """
        保存超时规则集与白名单（整体替换；在职/阈值/mode/范围字段校验非法整体拒绝；
        范围绑定归一——新旧关键词合并去空去重仅写 room_keywords, 并回写 legacy 首关键词）。

        :param rules: 规则集 [{name, staff_wx_ids, threshold_seconds, room_keywords?, room_keyword?,
                               owner_wx_ids?, schedule?, notify_wx_ids?}]
        :type rules: List[Dict[str, Any]]
        :param whitelist: 自定义白名单 [{word, mode: contains|exact}]
        :type whitelist: List[Dict[str, Any]]
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: (rules, whitelist)
        :rtype: Tuple[List[Any], List[Any]]
        :raises AppException: 结构/在职/阈值/模式/范围字段非法
        """
        all_wx: List[str] = []
        for rule in rules:
            all_wx.extend(_validate_rule_shape(rule, allow_duty=True, allow_notify=True))
        for entry in whitelist:
            if (
                not isinstance(entry.get("word"), str)
                or not entry["word"].strip()
                or entry.get("mode")
                not in (
                    "contains",
                    "exact",
                )
            ):
                raise AppException(code=400, message=f"非法白名单条目: {entry.get('word')}", status_code=400)
        # ── 范围绑定归一（spec: reply-timeout-rules「规则范围绑定存储契约」, 见 _normalize_rule_scope）──
        rules = [_normalize_rule_scope(rule) for rule in rules]
        staff_map = await StaffRepository(self.repo.db).map_active_by_wx_user_ids(sorted(set(all_wx)))
        missing = [w for w in sorted(set(all_wx)) if w not in staff_map]
        if missing:
            raise AppException(
                code=400,
                message=f"规则账号不存在或已离职: {', '.join(missing)}",
                status_code=400,
            )
        await self.repo.upsert(KEY_TIMEOUT_RULES, rules, updated_by)
        await self.repo.upsert(KEY_TIMEOUT_WHITELIST, whitelist, updated_by)
        return rules, whitelist

    async def get_report_timeout_config(self) -> ReportTimeoutConfig:
        """
        读日报超时统计生效配置（全局阈值 + 分档规则, 未配置回落 900/空规则；
        与提醒配置相互独立, 提醒开关/阈值调整不影响本读数）。

        :return: 生效配置
        :rtype: ReportTimeoutConfig
        """
        threshold = await self.repo.get_value(KEY_REPORT_TIMEOUT_THRESHOLD, DEFAULT_THRESHOLD_SECONDS)
        rules = await self.repo.get_value(KEY_REPORT_TIMEOUT_RULES, [])
        if not isinstance(threshold, int) or isinstance(threshold, bool):
            threshold = DEFAULT_THRESHOLD_SECONDS
        if not THRESHOLD_MIN_SECONDS <= threshold <= THRESHOLD_MAX_SECONDS:
            threshold = DEFAULT_THRESHOLD_SECONDS
        if not isinstance(rules, list):
            rules = []
        return ReportTimeoutConfig(threshold_seconds=threshold, rules=rules)

    async def save_report_timeout_threshold(self, threshold_seconds: int, updated_by: Optional[str] = None) -> int:
        """
        写日报超时全局阈值（值域校验失败抛业务异常, 原值不变）。

        :param threshold_seconds: 全局默认阈值秒
        :type threshold_seconds: int
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: 写入后的阈值秒
        :rtype: int
        :raises AppException: 阈值越界或类型非法
        """
        if (
            not isinstance(threshold_seconds, int)
            or isinstance(threshold_seconds, bool)
            or not (THRESHOLD_MIN_SECONDS <= threshold_seconds <= THRESHOLD_MAX_SECONDS)
        ):
            raise AppException(
                code=400,
                message=f"阈值需为 {THRESHOLD_MIN_SECONDS}-{THRESHOLD_MAX_SECONDS} 的整数秒（1-60 分钟，按分钟录入）",
                status_code=400,
            )
        await self.repo.upsert(KEY_REPORT_TIMEOUT_THRESHOLD, threshold_seconds, updated_by)
        return threshold_seconds

    async def save_report_timeout_rules(
        self,
        rules: List[Dict[str, Any]],
        updated_by: Optional[str] = None,
    ) -> List[Any]:
        """
        保存日报超时分档规则集（整体替换；结构校验与提醒规则同构——名称/阈值/范围/时段/在职校验
        非法整体拒绝, 值班类型与通知对象不支持；范围绑定归一同提醒）。

        :param rules: 规则集 [{name, staff_wx_ids, threshold_seconds, room_keywords?, room_keyword?,
                               owner_wx_ids?, schedule?}]
        :type rules: List[Dict[str, Any]]
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: 归一后的规则集
        :rtype: List[Any]
        :raises AppException: 结构/在职/阈值/范围字段非法或含值班类型
        """
        all_wx: List[str] = []
        for rule in rules:
            all_wx.extend(_validate_rule_shape(rule, allow_duty=False, allow_notify=False))
        normalized_rules: List[Dict[str, Any]] = []
        for rule in rules:
            new_rule = _normalize_rule_scope(rule)
            new_rule.pop("notify_wx_ids", None)  # 日报超时无通知语义, 丢弃防脏数据
            normalized_rules.append(new_rule)
        staff_map = await StaffRepository(self.repo.db).map_active_by_wx_user_ids(sorted(set(all_wx)))
        missing = [w for w in sorted(set(all_wx)) if w not in staff_map]
        if missing:
            raise AppException(
                code=400,
                message=f"规则账号不存在或已离职: {', '.join(missing)}",
                status_code=400,
            )
        await self.repo.upsert(KEY_REPORT_TIMEOUT_RULES, normalized_rules, updated_by)
        return normalized_rules

    async def append_filter_word(self, word: str, updated_by: Optional[str] = None) -> Dict[str, Any]:
        """
        追加过滤词条（spec: timeout-filter-pool「超时记录过滤池」）。

        以完全匹配模式进入自定义白名单（与控制中心同池同生效路径）；
        幂等：词条已存在（预置或自定义）跳过不重复录入。

        :param word: 词条（通常为超时事件首条客户消息内容）
        :type word: str
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: {word, added}（added=False 表示词条已存在）
        :rtype: Dict[str, Any]
        :raises AppException: 空内容 / 非文本占位（如【图片】/[image]）被拒绝
        """
        cleaned = (word or "").strip()
        is_bracket_placeholder = (cleaned.startswith("【") and cleaned.endswith("】")) or (
            cleaned.startswith("[") and cleaned.endswith("]")
        )
        if not cleaned or is_placeholder_excerpt(cleaned, None) or is_bracket_placeholder:
            raise AppException(code=400, message="仅支持文本内容入池（空/非文本占位被拒绝）", status_code=400)
        _, whitelist = await self.get_timeout_rules()
        if cleaned in PRESET_WHITELIST_WORDS or any(
            str(e.get("word", "")).strip() == cleaned for e in whitelist if isinstance(e, dict)
        ):
            return {"word": cleaned, "added": False}
        whitelist = list(whitelist) + [{"word": cleaned, "mode": "exact", "source": "timeout_record"}]
        await self.repo.upsert(KEY_TIMEOUT_WHITELIST, whitelist, updated_by)
        return {"word": cleaned, "added": True}

    async def list_filter_words(self) -> Dict[str, Any]:
        """
        过滤词库全量查询（预置词库 + 自定义词条）。

        :return: {preset: [词], custom: [{word, mode, source?}]}
        :rtype: Dict[str, Any]
        """
        _, whitelist = await self.get_timeout_rules()
        return {"preset": sorted(PRESET_WHITELIST_WORDS), "custom": whitelist}

    async def remove_filter_word(self, word: str, updated_by: Optional[str] = None) -> Dict[str, Any]:
        """
        删除自定义过滤词条（预置词库只读不可删）。

        :param word: 词条
        :type word: str
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: {word, removed}（removed=False 表示词条不存在）
        :rtype: Dict[str, Any]
        :raises AppException: 词条属预置词库时拒绝
        """
        cleaned = (word or "").strip()
        if cleaned in PRESET_WHITELIST_WORDS:
            raise AppException(code=400, message="预置词库只读，不可删除", status_code=400)
        _, whitelist = await self.get_timeout_rules()
        remaining = [e for e in whitelist if not (isinstance(e, dict) and str(e.get("word", "")).strip() == cleaned)]
        if len(remaining) == len(whitelist):
            return {"word": cleaned, "removed": False}
        await self.repo.upsert(KEY_TIMEOUT_WHITELIST, remaining, updated_by)
        return {"word": cleaned, "removed": True}

    async def get_report_push_config(self) -> "ReportPushConfig":
        """
        读报告推送生效配置（开关 + 接收人, 未配置回落环境变量, 异常值回落默认）。

        :return: 生效配置
        :rtype: ReportPushConfig
        """
        enabled = await self.repo.get_value(KEY_REPORT_PUSH_ENABLED, settings.REPORT_SHARE_AUTO_PUSH)
        receivers = await self.repo.get_value(KEY_REPORT_PUSH_RECEIVERS, list(settings.WEWORK_BOT_RECEIVERS))
        if not isinstance(enabled, bool):
            enabled = bool(settings.REPORT_SHARE_AUTO_PUSH)
        if not isinstance(receivers, list) or not all(isinstance(r, str) and r.strip() for r in receivers):
            receivers = list(settings.WEWORK_BOT_RECEIVERS)
        return ReportPushConfig(enabled=enabled, receivers=sorted(set(receivers)))

    async def save_report_push(
        self,
        enabled: bool,
        receivers: List[str],
        updated_by: Optional[str] = None,
    ) -> "ReportPushConfig":
        """
        写报告推送配置（接收人逐个校验在职, 非法整体拒绝）。

        :param enabled: 推送开关
        :type enabled: bool
        :param receivers: 接收人 wx_user_id 列表
        :type receivers: List[str]
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: 生效配置
        :rtype: ReportPushConfig
        :raises AppException: 开关类型非法或接收人不存在/已离职
        """
        if not isinstance(enabled, bool):
            raise AppException(code=400, message="开关必须为布尔值", status_code=400)
        cleaned = sorted({r.strip() for r in receivers if isinstance(r, str) and r.strip()})
        if not cleaned:
            raise AppException(code=400, message="接收人列表不能为空", status_code=400)
        staff_map = await StaffRepository(self.repo.db).map_active_by_wx_user_ids(cleaned)
        missing = [r for r in cleaned if r not in staff_map]
        if missing:
            raise AppException(
                code=400,
                message=f"以下接收人不存在或已离职: {', '.join(missing)}",
                status_code=400,
            )
        await self.repo.upsert(KEY_REPORT_PUSH_ENABLED, enabled, updated_by)
        await self.repo.upsert(KEY_REPORT_PUSH_RECEIVERS, cleaned, updated_by)
        return ReportPushConfig(enabled=enabled, receivers=cleaned)

    async def get_admin_group_config(self) -> Dict[str, Any]:
        """
        读管理群推送配置（未配置回落关闭+空地址）。

        :return: {enabled, webhook_url}
        :rtype: Dict[str, Any]
        """
        value = await self.repo.get_value(KEY_ADMIN_GROUP, {})
        if not isinstance(value, dict):
            value = {}
        return {
            "enabled": bool(value.get("enabled", False)),
            "webhook_url": str(value.get("webhook_url", "") or ""),
        }

    async def save_admin_group_config(
        self, enabled: bool, webhook_url: str, updated_by: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        保存管理群推送配置（webhook 地址须 https:// 开头, 非法拒绝）。

        :param enabled: 开关
        :type enabled: bool
        :param webhook_url: 群机器人地址
        :type webhook_url: str
        :param updated_by: 变更人
        :type updated_by: Optional[str]
        :return: {enabled, webhook_url}
        :rtype: Dict[str, Any]
        :raises AppException: 地址格式非法或开启时地址为空
        """
        if not isinstance(enabled, bool):
            raise AppException(code=400, message="开关必须为布尔值", status_code=400)
        url = webhook_url.strip()
        if enabled and not url.startswith("https://"):
            raise AppException(code=400, message="开启推送时 webhook 地址须为 https:// 开头", status_code=400)
        if url and not url.startswith("https://"):
            raise AppException(code=400, message="webhook 地址须为 https:// 开头", status_code=400)
        value = {"enabled": enabled, "webhook_url": url}
        await self.repo.upsert(KEY_ADMIN_GROUP, value, updated_by)
        return value


@dataclass
class ReportPushConfig:
    """
    报告推送生效配置（推送任务每轮读取）。

    :ivar enabled: 推送开关
    :ivar receivers: 接收人 wx_user_id 列表（排序去重）
    """

    enabled: bool
    receivers: List[str]
