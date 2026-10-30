#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: staff_directory_sync.py
# @Author: 万思磊
# @Date: 2026/10/30
# @Desc: 员工通讯录同步 — 拉企微通讯录全量（CORP_SECRET 凭证）一键注册缺失员工、
#        标记离职（仅限「通讯录同步」来源的员工从通讯录消失时；群成员推导注册的
#        关联企业/外部人员不在通讯录属正常, 不误伤）。

from datetime import date
from typing import Any, Dict, List

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.models.staff import Staff
from utils.logger_setup import logger

_API_BASE = "https://qyapi.weixin.qq.com/cgi-bin"
# 通讯录同步来源标记（离职判定仅作用于该来源）
SOURCE_TAG = "通讯录同步"


def _is_bot(wx_user_id: str, name: str) -> bool:
    """
    过滤机器人/服务号账号（不入员工表）。

    :param wx_user_id: 企微 userid
    :type wx_user_id: str
    :param name: 姓名
    :type name: str
    :return: 是否机器人
    :rtype: bool
    """
    if any(k in (name or "") for k in ("助手", "播报", "通知", "机器人")):
        return True
    return "GuanMaiKeFu" in wx_user_id or wx_user_id in ("maiyun",) or wx_user_id.startswith("aGuanMai")


async def _fetch_directory() -> Dict[str, str]:
    """
    拉取企微通讯录全量 userid → 姓名（token → 部门清单 → 逐部门成员并集）。

    :return: userid → 姓名 映射
    :rtype: Dict[str, str]
    :raises AppException: 凭证缺失或企微 API 失败
    """
    if not settings.WEWORK_CORPID or not settings.WEWORK_CORP_SECRET:
        raise AppException(
            code=400, message="未配置企微通讯录凭证（WEWORK_CORPID/WEWORK_CORP_SECRET）", status_code=400
        )
    async with httpx.AsyncClient(timeout=30) as http:
        token_resp = (
            await http.get(
                f"{_API_BASE}/gettoken",
                params={"corpid": settings.WEWORK_CORPID, "corpsecret": settings.WEWORK_CORP_SECRET},
            )
        ).json()
        if token_resp.get("errcode") != 0:
            raise AppException(code=502, message=f"企微 gettoken 失败: {token_resp.get('errmsg')}", status_code=502)
        token = token_resp["access_token"]
        users: Dict[str, str] = {}
        dept_resp = (await http.get(f"{_API_BASE}/department/list", params={"access_token": token})).json()
        if dept_resp.get("errcode") != 0:
            raise AppException(code=502, message=f"企微部门拉取失败: {dept_resp.get('errmsg')}", status_code=502)
        department_ids = {d["id"] for d in dept_resp.get("department", [])} | {1}
        for dep in department_ids:
            resp = (
                await http.get(
                    f"{_API_BASE}/user/simplelist",
                    params={"access_token": token, "department_id": dep, "fetch_child": 1},
                )
            ).json()
            if resp.get("errcode") != 0:
                logger.bind(department_id=dep, errcode=resp.get("errcode")).warning("通讯录部门拉取失败(跳过)")
                continue
            for u in resp.get("userlist", []):
                users[u["userid"]] = u.get("name", "")
    return users


async def sync_directory(db: AsyncSession) -> Dict[str, Any]:
    """
    一键同步：注册通讯录缺失员工（通讯录同步来源标记）+ 标记离职
    （通讯录同步来源且已从通讯录消失）。返回摘要。

    :param db: 数据库会话
    :type db: AsyncSession
    :return: {directory_total, added, deactivated, staff_total}
    :rtype: Dict[str, Any]
    """
    directory = {wx: name for wx, name in (await _fetch_directory()).items() if not _is_bot(wx, name)}
    staff_rows: List[Staff] = (await db.execute(select(Staff).where(Staff.is_deleted == 0))).scalars().all()
    by_wx = {s.wx_user_id: s for s in staff_rows}

    added_wx: List[str] = []
    for wx, name in directory.items():
        if wx not in by_wx:
            db.add(
                Staff(
                    wx_user_id=wx,
                    name=name or wx,
                    is_active=True,
                    remark=f"{SOURCE_TAG} {date.today().isoformat()}",
                )
            )
            added_wx.append(wx)
    deactivated_wx: List[str] = []
    for wx, staff in by_wx.items():
        if wx not in directory and staff.is_active and (staff.remark or "").startswith(SOURCE_TAG):
            staff.is_active = False
            deactivated_wx.append(wx)

    await db.flush()
    total = len(by_wx) + len(added_wx)
    logger.bind(added=len(added_wx), deactivated=len(deactivated_wx), directory=len(directory)).info(
        "通讯录员工同步完成"
    )
    return {
        "directory_total": len(directory),
        "added": len(added_wx),
        "added_sample": sorted(added_wx)[:10],
        "deactivated": len(deactivated_wx),
        "deactivated_sample": sorted(deactivated_wx)[:10],
        "staff_total": total,
    }
