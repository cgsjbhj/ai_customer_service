#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_sync.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定自动维护 — 群名代号规则引擎 + 变更提案服务（spec: binding-sync）。
#        规则集可配置（控制中心, 未配置回落 DEFAULT_RULES）；检测到"群名变更 → 推断负责人变化"
#        时不直接改数（review 档产提案, auto 档免审直改并留痕）。

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.binding_change_proposal import BindingChangeProposal
from app.models.room import Room
from app.repositories.room_binding import RoomBindingRepository
from app.repositories.staff import StaffRepository
from app.services.room_service import save_room_bindings
from app.services.system_config_service import SystemConfigService
from utils.logger_setup import logger

# ── 规则模型：type ∈ prefix（群名前缀）/ code（括号代号）/ contains（包含子串） ──
RULE_PREFIX = "prefix"
RULE_CODE = "code"
RULE_CONTAINS = "contains"

XINGJIAGOU_FIVE = ["zhibanjingli", "linyanchan", "tanzhengrong", "TianYi", "zouye"]

# 默认规则集（2026-10-26 全量 4525 群验证：3540 一致 / 13 错 / 55 缺全部可由该规则集解释；
# wx_user_id 取自在职员工表口径）
DEFAULT_RULES: List[Dict[str, Any]] = (
    [
        {"type": RULE_PREFIX, "pattern": p, "staff": XINGJIAGOU_FIVE}
        for p in ("【央厨", "【新架构", "【轻巧", "【观麦轻巧")
    ]
    + [
        {"type": RULE_CONTAINS, "pattern": "AI录单*飞", "staff": ["lincanfei"]},
        {"type": RULE_CONTAINS, "pattern": "AI录单*希", "staff": ["LiXiXi"]},
        {"type": RULE_CONTAINS, "pattern": "AI录单*杰", "staff": ["shezhuojie"]},
        {"type": RULE_CONTAINS, "pattern": "AI录单x林", "staff": ["linyanchan"]},
        {"type": RULE_CONTAINS, "pattern": "AI录单X林", "staff": ["linyanchan"]},
    ]
    + [
        {"type": RULE_CODE, "pattern": "乐", "staff": ["jiangyile"]},
        {"type": RULE_CODE, "pattern": "陆", "staff": ["LuYu"]},
        {"type": RULE_CODE, "pattern": "梅", "staff": ["shichunmei"]},
        {"type": RULE_CODE, "pattern": "曾", "staff": ["ZengJia"]},
        {"type": RULE_CODE, "pattern": "高", "staff": ["zhangzhigao"]},
        {"type": RULE_CODE, "pattern": "玟", "staff": ["ZhouMin01"]},
        {"type": RULE_CODE, "pattern": "曹", "staff": ["caodan"]},
        {"type": RULE_CODE, "pattern": "丹", "staff": ["caodan"]},
        {"type": RULE_CODE, "pattern": "琳", "staff": ["chenhuilin"]},
        {"type": RULE_CODE, "pattern": "慧", "staff": ["chenhuilin"]},
        {"type": RULE_CODE, "pattern": "蒋", "staff": ["jianghongpeng"]},
        {"type": RULE_CODE, "pattern": "彭", "staff": ["pengli"]},
        {"type": RULE_CODE, "pattern": "贝", "staff": ["tangbei"]},
        {"type": RULE_CODE, "pattern": "燕", "staff": ["linyanchan"]},
        {"type": RULE_CODE, "pattern": "谭", "staff": ["TanLiang"]},
        {"type": RULE_CODE, "pattern": "亮", "staff": ["TanLiang"]},
        {"type": RULE_CODE, "pattern": "罗", "staff": ["LuoYiMing"]},
        {"type": RULE_CODE, "pattern": "凯", "staff": ["WangKai"]},
        {"type": RULE_CODE, "pattern": "薇", "staff": ["xiaoziwei"]},
        {"type": RULE_CODE, "pattern": "飞", "staff": ["lincanfei"]},
        {"type": RULE_CODE, "pattern": "希", "staff": ["LiXiXi"]},
        {"type": RULE_CODE, "pattern": "杰", "staff": ["shezhuojie"]},
    ]
)

_paren_re = re.compile(r"[(（]([^()（）]{1,3})[)）]")
# 括号噪音词（地名/仓词, 2026-10-26 全量分析实测）: 不计为代号候选
_CODE_NOISE = {
    "分仓",
    "新仓",
    "总仓",
    "分店",
    "福建",
    "成都",
    "武汉",
    "深圳",
    "观麦",
    "五佳",
    "咸宁",
    "新兴",
    "北京",
    "杭州",
}
_EMOJI_STRIP = "🌟✨⭐ "


@dataclass
class BindingInference:
    """
    一次群名推断结果。

    :ivar staff_wx_ids: 负责人 wx_user_id 集合（排序）
    :ivar rule_desc: 命中规则描述（type:pattern）
    """

    staff_wx_ids: List[str]
    rule_desc: str


def infer_binding(room_name: str, rules: List[Dict[str, Any]]) -> Optional[BindingInference]:
    """
    群名 → 负责人集合推断（纯函数, 幂等）。优先级：前缀 > 包含 > 括号代号；
    括号全/半角归一、`c` 前缀清洗；未命中任何规则返回 None（未知代号/无代号均不出手）。

    :param room_name: 群名
    :type room_name: str
    :param rules: 生效规则集
    :type rules: List[Dict[str, Any]]
    :return: 推断结果或 None
    :rtype: Optional[BindingInference]
    """
    stripped = room_name.lstrip(_EMOJI_STRIP).lstrip()
    for rule in rules:
        if rule.get("type") == RULE_PREFIX and stripped.startswith(rule["pattern"]):
            return BindingInference(staff_wx_ids=sorted(set(rule["staff"])), rule_desc=f"prefix:{rule['pattern']}")
    for rule in rules:
        if rule.get("type") == RULE_CONTAINS and rule["pattern"] in room_name:
            return BindingInference(staff_wx_ids=sorted(set(rule["staff"])), rule_desc=f"contains:{rule['pattern']}")
    code_rules = {str(r["pattern"]).strip(): r for r in rules if r.get("type") == RULE_CODE}
    for match in _paren_re.finditer(room_name):
        code = match.group(1).strip()
        if code[:1] in ("c", "C") and len(code) > 1:
            code = code[1:].strip()
        rule = code_rules.get(code)
        if rule is not None:
            return BindingInference(staff_wx_ids=sorted(set(rule["staff"])), rule_desc=f"code:{code}")
    return None


def detect_unknown_codes(room_name: str, rules: List[Dict[str, Any]]) -> List[str]:
    """
    探测群名中的未收录括号代号（1-2 字、非地名等噪音词之外的候选；含 c 前缀清洗）。

    :param room_name: 群名
    :type room_name: str
    :param rules: 生效规则集
    :type rules: List[Dict[str, Any]]
    :return: 未命中规则的代号列表
    :rtype: List[str]
    """
    known = {str(r["pattern"]).strip() for r in rules if r.get("type") == RULE_CODE}
    unknown: List[str] = []
    for match in _paren_re.finditer(room_name):
        code = match.group(1).strip()
        if code[:1] in ("c", "C") and len(code) > 1:
            code = code[1:].strip()
        if 1 <= len(code) <= 2 and code not in known and code not in _CODE_NOISE and code not in unknown:
            unknown.append(code)
    return unknown


class BindingSyncService:
    """绑定自动维护服务：改名钩子 + 每日全量比对 + 提案/应用（mode 三档）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _load_mode_and_rules(self) -> Tuple[str, List[Dict[str, Any]]]:
        """
        读生效模式（off/review/auto）与规则集（未配置回落默认）。

        :return: (mode, rules)
        :rtype: Tuple[str, List[Dict[str, Any]]]
        """
        config = SystemConfigService(self.db)
        mode = await config.get_value("binding_auto_sync.mode", "review")
        if mode not in ("off", "review", "auto"):
            mode = "review"
        rules = await config.get_value("binding_sync.rules", DEFAULT_RULES)
        if not isinstance(rules, list) or not rules:
            rules = DEFAULT_RULES
        return mode, rules

    async def _current_binding_wx(self, roomid: str) -> List[str]:
        """
        当前绑定负责人 wx 集合（仅员工绑定; 部门绑定场景返回并集展开）。

        :param roomid: 群 ID
        :type roomid: str
        :return: 排序后的 wx 列表
        :rtype: List[str]
        """
        resolution = (await RoomBindingRepository(self.db).resolve_responders([roomid])).get(roomid)
        if resolution is None:
            return []
        return sorted(resolution.responder_wx_user_ids)

    async def check_room(self, roomid: str, old_name: str, new_name: str) -> Optional[BindingChangeProposal]:
        """
        群名变更钩子：推断新名负责人并与当前绑定比对，产出提案或直改（auto）。

        :param roomid: 群 ID
        :type roomid: str
        :param old_name: 旧群名
        :type old_name: str
        :param new_name: 新群名
        :type new_name: str
        :return: 生成的提案（无漂移/关/off 返回 None）
        :rtype: Optional[BindingChangeProposal]
        """
        mode, rules = await self._load_mode_and_rules()
        if mode == "off":
            return None
        inference = infer_binding(new_name, rules)
        if inference is None:
            return None
        current = await self._current_binding_wx(roomid)
        if current == inference.staff_wx_ids:
            return None
        if mode == "auto":
            applied = await self._apply(roomid, inference.staff_wx_ids)
            if not applied:
                return None
            proposal, _ = await self._upsert_proposal(
                roomid, old_name, new_name, current, inference, source="auto", status="approved"
            )
            logger.bind(roomid=roomid, old=current, new=inference.staff_wx_ids, source="auto").info(
                "绑定自动跟随(auto)"
            )
            return proposal
        proposal, _ = await self._upsert_proposal(roomid, old_name, new_name, current, inference, source="rename")
        return proposal

    async def sync_all(self) -> Dict[str, Any]:
        """
        每日全量比对（off 返回空摘要）。统计：提案新建/更新、auto 应用、无漂移、未知代号清单。

        :return: 运行摘要
        :rtype: Dict[str, Any]
        """
        mode, rules = await self._load_mode_and_rules()
        summary: Dict[str, Any] = {"mode": mode, "proposals": 0, "auto_applied": 0, "unchanged": 0, "unknown": {}}
        if mode == "off":
            return summary
        rooms = (await self.db.execute(select(Room.roomid, Room.room_name))).all()
        for roomid, room_name in rooms:
            name = room_name or ""
            inference = infer_binding(name, rules)
            if inference is None:
                for code in detect_unknown_codes(name, rules):
                    summary["unknown"][code] = summary["unknown"].get(code, 0) + 1
                continue
            current = await self._current_binding_wx(roomid)
            if current == inference.staff_wx_ids:
                summary["unchanged"] += 1
                continue
            if mode == "auto":
                if await self._apply(roomid, inference.staff_wx_ids):
                    summary["auto_applied"] += 1
                    await self._upsert_proposal(
                        roomid, name, name, current, inference, source="daily", status="approved"
                    )
            else:
                _, created = await self._upsert_proposal(roomid, name, name, current, inference, source="daily")
                if created:
                    summary["proposals"] += 1
        return summary

    async def _apply(self, roomid: str, staff_wx_ids: List[str]) -> bool:
        """
        应用绑定替换（wx → staff id, 走 save_room_bindings 单源语义含 owner 快照）。

        :param roomid: 群 ID
        :type roomid: str
        :param staff_wx_ids: 目标负责人 wx 集合
        :type staff_wx_ids: List[str]
        :return: 是否成功（员工缺失/群不存在返回 False 并记日志）
        :rtype: bool
        """
        staff_map = await StaffRepository(self.db).map_active_by_wx_user_ids(staff_wx_ids)
        missing = [w for w in staff_wx_ids if w not in staff_map]
        if missing:
            logger.bind(roomid=roomid, missing=missing).warning("绑定跟随跳过：规则命中员工不存在或已离职")
            return False
        try:
            await save_room_bindings(self.db, roomid, [staff_map[w].id for w in staff_wx_ids], [])
        except Exception as exc:  # noqa: BLE001  单群失败不中断全量
            logger.bind(roomid=roomid, error=str(exc)).warning("绑定跟随应用失败(跳过该群)")
            await self.db.rollback()
            return False
        return True

    async def _upsert_proposal(
        self,
        roomid: str,
        old_name: str,
        new_name: str,
        current: List[str],
        inference: BindingInference,
        source: str,
        status: str = "pending",
    ) -> Optional[BindingChangeProposal]:
        """
        写/更新待审提案（同群 pending 唯一：存在则刷新内容与时间）。

        :param roomid: 群 ID
        :type roomid: str
        :param old_name: 旧群名
        :param old_name: str
        :param new_name: 新群名
        :type new_name: str
        :param current: 当前绑定 wx 列表
        :type current: List[str]
        :param inference: 推断结果
        :type inference: BindingInference
        :param source: 触发源 rename/daily/auto
        :type source: str
        :param status: 提案状态
        :type status: str
        :return: (提案对象, 是否新建)
        :rtype: Tuple[Optional[BindingChangeProposal], bool]
        """
        rows = await self.db.execute(
            select(BindingChangeProposal).where(
                BindingChangeProposal.roomid == roomid, BindingChangeProposal.status == "pending"
            )
        )
        existing = rows.scalars().first()
        if existing is not None:
            existing.old_room_name = old_name
            existing.new_room_name = new_name
            existing.current_binding = json.dumps(current, ensure_ascii=False)
            existing.inferred_binding = json.dumps(inference.staff_wx_ids, ensure_ascii=False)
            existing.rule_desc = inference.rule_desc
            existing.source = source
            await self.db.flush()
            return existing, False
        proposal = BindingChangeProposal(
            roomid=roomid,
            old_room_name=old_name,
            new_room_name=new_name,
            current_binding=json.dumps(current, ensure_ascii=False),
            inferred_binding=json.dumps(inference.staff_wx_ids, ensure_ascii=False),
            rule_desc=inference.rule_desc,
            source=source,
            status=status,
        )
        self.db.add(proposal)
        await self.db.flush()
        return proposal, True
