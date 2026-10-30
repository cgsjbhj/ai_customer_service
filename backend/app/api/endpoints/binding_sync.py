#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: binding_sync.py
# @Author: 万思磊
# @Date: 2026/10/29
# @Desc: 绑定自动维护端点 — 变更提案列表/审核决策 + 规则集读写 + 模式开关与状态
#        （spec: binding-sync「审核应用」「推断规则可配置」，全部 POST 受认证保护）

import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.exceptions import AppException
from app.models.binding_change_proposal import BindingChangeProposal
from app.models.user import User
from app.repositories.staff import StaffRepository
from app.schemas.binding_sync import (
    BindingRulesResponse,
    BindingRulesSaveRequest,
    BindingSyncStatusResponse,
    ModeSaveRequest,
    ProposalDecideRequest,
    ProposalItem,
    ProposalListRequest,
    ProposalListResponse,
)
from app.schemas.common import ApiResponse, success
from app.services.binding_sync import DEFAULT_RULES
from app.services.room_service import save_room_bindings
from app.services.system_config_service import SystemConfigService

router = APIRouter(tags=["binding-sync"])

DictType = Dict[str, Any]

KEY_MODE = "binding_auto_sync.mode"
KEY_RULES = "binding_sync.rules"
_VALID_MODES = ("off", "review", "auto")
_VALID_RULE_TYPES = ("prefix", "code", "contains")


def _now() -> datetime:
    """
    当前 UTC 时间（决策时间戳）。

    :return: tz-aware 当前时间
    :rtype: datetime
    """
    return datetime.now(timezone.utc)


@router.post("/binding-sync/proposals/list")
async def list_proposals(
    req: ProposalListRequest, db: AsyncSession = Depends(get_db)
) -> ApiResponse[ProposalListResponse]:
    """绑定变更提案列表（默认待审）。"""
    conditions = [BindingChangeProposal.is_deleted == 0]
    if req.status:
        conditions.append(BindingChangeProposal.status == req.status)
    total = (await db.execute(select(func.count()).select_from(BindingChangeProposal).where(*conditions))).scalar() or 0
    rows = await db.execute(
        select(BindingChangeProposal)
        .where(*conditions)
        .order_by(BindingChangeProposal.created_at.desc())
        .offset((req.page - 1) * req.page_size)
        .limit(req.page_size)
    )
    items = [ProposalItem.model_validate(p) for p in rows.scalars().all()]
    return success(ProposalListResponse(items=items, page=req.page, page_size=req.page_size, total=int(total)))


@router.post("/binding-sync/proposals/decide")
async def decide_proposal(
    req: ProposalDecideRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[ProposalItem]:
    """审核决策：同意即在系统中直接更新绑定关系（同人工保存语义含 owner 快照）；拒绝留痕。"""
    if req.action not in ("approve", "reject"):
        raise AppException(code=400, message="action 须为 approve 或 reject", status_code=400)
    proposal = (
        (
            await db.execute(
                select(BindingChangeProposal).where(
                    BindingChangeProposal.id == req.id, BindingChangeProposal.is_deleted == 0
                )
            )
        )
        .scalars()
        .first()
    )
    if proposal is None:
        raise AppException(code=404, message="提案不存在", status_code=404)
    if proposal.status != "pending":
        raise AppException(code=400, message=f"提案已处理（{proposal.status}）", status_code=400)

    if req.action == "approve":
        wx_ids: List[str] = json.loads(proposal.inferred_binding or "[]")
        staff_map = await StaffRepository(db).map_active_by_wx_user_ids(wx_ids)
        missing = [w for w in wx_ids if w not in staff_map]
        if missing:
            raise AppException(
                code=400,
                message=f"推断负责人不存在或已离职: {', '.join(missing)}（可拒绝该提案）",
                status_code=400,
            )
        await save_room_bindings(db, proposal.roomid, [staff_map[w].id for w in wx_ids], [])
    proposal.status = "approved" if req.action == "approve" else "rejected"
    proposal.decided_by = user.username
    proposal.decided_at = _now()
    await db.commit()
    return success(ProposalItem.model_validate(proposal))


async def _validate_rules(db: AsyncSession, rules: List[Any]) -> List[DictType]:
    """
    校验规则集结构与人在职性，非法整体拒绝。

    :param db: 数据库会话
    :type db: AsyncSession
    :param rules: 请求规则列表
    :type rules: List[Any]
    :return: 清洗后的规则字典列表
    :rtype: List[DictType]
    """
    if not rules:
        raise AppException(code=400, message="规则集不能为空", status_code=400)
    cleaned: List[DictType] = []
    all_wx: List[str] = []
    for rule in rules:
        rtype = rule.type
        pattern = rule.pattern.strip()
        staff = sorted({s.strip() for s in rule.staff if s.strip()})
        if rtype not in _VALID_RULE_TYPES or not pattern or not staff:
            raise AppException(code=400, message=f"非法规则: {pattern or rtype}", status_code=400)
        cleaned.append({"type": rtype, "pattern": pattern, "staff": staff})
        all_wx.extend(staff)
    staff_map = await StaffRepository(db).map_active_by_wx_user_ids(sorted(set(all_wx)))
    missing = [w for w in sorted(set(all_wx)) if w not in staff_map]
    if missing:
        raise AppException(
            code=400,
            message=f"规则负责人不存在或已离职: {', '.join(missing)}",
            status_code=400,
        )
    return cleaned


@router.post("/binding-sync/rules/get")
async def get_rules(db: AsyncSession = Depends(get_db)) -> ApiResponse[BindingRulesResponse]:
    """读生效规则集（未配置返回内置默认集）。"""
    rules = await SystemConfigService(db).get_value(KEY_RULES, None)
    if isinstance(rules, list) and rules:
        return success(BindingRulesResponse(rules=rules, is_default=False))
    return success(BindingRulesResponse(rules=DEFAULT_RULES, is_default=True))


@router.post("/binding-sync/rules/save")
async def save_rules(
    req: BindingRulesSaveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[BindingRulesResponse]:
    """保存规则集（整体替换；结构/在职校验非法整体拒绝；次日检查生效, 改名钩子即时生效）。"""
    cleaned = await _validate_rules(db, list(req.rules))
    await SystemConfigService(db).save_value(KEY_RULES, cleaned, updated_by=user.username)
    await db.commit()
    return success(BindingRulesResponse(rules=cleaned, is_default=False))


@router.post("/binding-sync/mode/save")
async def save_mode(
    req: ModeSaveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiResponse[BindingSyncStatusResponse]:
    """保存维护模式（off/review/auto，默认 review；热生效）。"""
    if req.mode not in _VALID_MODES:
        raise AppException(code=400, message=f"mode 须为 {'/'.join(_VALID_MODES)}", status_code=400)
    await SystemConfigService(db).save_value(KEY_MODE, req.mode, updated_by=user.username)
    await db.commit()
    return await _status(db)


@router.post("/binding-sync/status")
async def status(db: AsyncSession = Depends(get_db)) -> ApiResponse[BindingSyncStatusResponse]:
    """绑定维护状态（模式 + 待审数 + 是否默认规则）。"""
    return await _status(db)


async def _status(db: AsyncSession) -> ApiResponse[BindingSyncStatusResponse]:
    """
    组装状态响应。

    :param db: 数据库会话
    :type db: AsyncSession
    :return: 状态响应
    :rtype: ApiResponse[BindingSyncStatusResponse]
    """
    mode = await SystemConfigService(db).get_value(KEY_MODE, "review")
    if mode not in _VALID_MODES:
        mode = "review"
    pending = (
        await db.execute(
            select(func.count())
            .select_from(BindingChangeProposal)
            .where(BindingChangeProposal.status == "pending", BindingChangeProposal.is_deleted == 0)
        )
    ).scalar() or 0
    rules = await SystemConfigService(db).get_value(KEY_RULES, None)
    is_default = not (isinstance(rules, list) and rules)
    return success(BindingSyncStatusResponse(mode=mode, pending_count=int(pending), is_default_rules=is_default))
