#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: member_sync.py
# @Author: 万思磊
# @Date: 2026/10/15
# @Desc: 每日企微群成员全量同步任务 — 从 chat_record_days 近 30 天已知群逐群刷新
#        wecom_external_users（update_existing=True），群详情经 Redis 跨轮缓存。
#        由增量采集任务拆出（原 fetcher.sync_all_known_members）：高频采集轮不再做全量同步，
#        成员同步是纯 REST+DB 流程，不初始化 C-SDK/RSA。

import asyncio
import os
from datetime import timedelta
from typing import Any, Dict, Tuple, Union

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import AsyncSessionLocal
from app.models.room import Room
from app.repositories.chat_record import ChatRecordRepository
from app.repositories.wecom_user import WecomExternalUserRepository
from scheduler.chat_sync.room_detail_cache import RoomDetailCache
from scheduler.chat_sync.wework_api import WeworkAPI
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger
from utils.time_utils import today_cst

# 已知群回看窗口（天）：与 chat_record_days 30 天物理清理窗口对齐
_KNOWN_ROOM_LOOKBACK_DAYS = 30

# API 限频间隔（秒）
_API_INTERVAL_SEC = 0.3


async def _get_room_detail(
    api: WeworkAPI,
    cache: RoomDetailCache,
    roomid: str,
) -> Union[Dict[str, Any], bool]:
    """
    取群详情：Redis 跨轮缓存 → 企微 API → 回写缓存。

    dict 与 False（获取失败/异常降级）均入缓存；限频 sleep 仅发生在实际调用后。

    :param api: 企微 REST API 客户端
    :type api: WeworkAPI
    :param cache: 群详情 Redis 跨轮缓存
    :type cache: RoomDetailCache
    :param roomid: 企微群聊 ID
    :type roomid: str
    :return: 群详情 dict 或 False（不可获取）
    :rtype: Union[Dict[str, Any], bool]
    """
    cached = await cache.get(roomid)
    if cached is not None:
        return cached
    try:
        detail = await api.get_group_detail(chat_id=roomid, need_name=1)
    except Exception:
        detail = False
        logger.warning(f"获取群 {roomid} 群详情异常，跳过该群")
    await cache.set(roomid, detail)
    await asyncio.sleep(_API_INTERVAL_SEC)
    return detail


async def sync_known_room_members(
    session_factory: "async_sessionmaker[AsyncSession]",
    api: WeworkAPI,
    target_userid: str,
    lookback_days: int = _KNOWN_ROOM_LOOKBACK_DAYS,
) -> Tuple[int, int]:
    """
    全量同步已知群成员到 wecom_external_users 表。

    已知群取 chat_record_days 近 lookback_days 天 distinct roomid（有消息即有行），
    逐群取详情（Redis 跨轮缓存，失败/非客户群跳过）后 bulk_upsert_from_group
    (update_existing=True) 刷新 name/user_type/group_name（group_id 不更新）。
    单群同步失败不中断整体流程。

    :param session_factory: 异步 session 工厂
    :type session_factory: async_sessionmaker[AsyncSession]
    :param api: 企微 REST API 客户端
    :type api: WeworkAPI
    :param target_userid: 目标机器人 userid
    :type target_userid: str
    :param lookback_days: 已知群回看窗口（天），默认 30
    :type lookback_days: int
    :return: (成功同步群数, 总群数)
    :rtype: Tuple[int, int]
    """
    since = today_cst() - timedelta(days=lookback_days)
    cache = RoomDetailCache()

    async with session_factory() as s:
        rooms = await ChatRecordRepository(s).list_recent_roomids(since)
    if not rooms:
        logger.info("无已知群，跳过全量成员同步")
        return 0, 0

    logger.info(f"开始全量成员同步: {len(rooms)} 个群 (回看 {lookback_days} 天)")

    synced_count = 0
    async with session_factory() as s:
        repo = WecomExternalUserRepository(s)

        for roomid, room_name_hint in rooms:
            try:
                group_detail = await _get_room_detail(api, cache, roomid)

                # False（非客户群/已解散/跨企业/异常）: 跳过该群，不写入 wecom_external_users
                if group_detail is False:
                    continue

                members = group_detail.get("member_list", [])
                if not members:
                    logger.debug(f"群 {roomid} member_list 为空，跳过")
                    continue

                group_name = group_detail.get("name", "") or room_name_hint or ""
                await repo.bulk_upsert_from_group(
                    roomid=roomid,
                    group_name=group_name,
                    members=members,
                    target_userid=target_userid,
                    update_existing=True,
                )
                # 群名回流：企微侧改名（负责人交接改代号）同步到 rooms 主数据（仅变化时命中行）
                if group_name:
                    await s.execute(
                        update(Room)
                        .where(Room.roomid == roomid, Room.room_name != group_name)
                        .values(room_name=group_name)
                    )
                synced_count += 1

            except Exception:
                logger.warning(f"同步群 {roomid} 成员失败，跳过")

        await s.commit()

    logger.info(f"全量成员同步完成: 成功 {synced_count}/{len(rooms)} 个群")
    return synced_count, len(rooms)


@task(
    id="daily_member_sync",
    name="每日企微群成员全量同步",
    hour="1",
    minute="5",
    needs_db=False,
)
async def daily_member_sync(ctx: TaskContext) -> None:
    """
    每日群成员全量同步任务（Asyncz 入口，01:05）。

    仅构建 WeworkAPI（REST 客户端），不初始化 C-SDK/RSA；
    已知群与刷新逻辑见 sync_known_room_members。

    :param ctx: 任务运行上下文（db 未使用）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    logger.info("开始每日群成员全量同步任务")

    corpid = os.getenv("WEWORK_CORPID", "")
    corp_secret = os.getenv("WEWORK_CORP_SECRET", "")
    if not corpid or not corp_secret:
        logger.error("缺少配置: WEWORK_CORPID / WEWORK_CORP_SECRET，跳过成员同步")
        return

    api = WeworkAPI(corpid=corpid, corp_secret=corp_secret)
    try:
        target_userid = os.getenv("WEWORK_TARGET_USERID", "maiyun")
        synced, total = await sync_known_room_members(AsyncSessionLocal, api, target_userid)
        logger.info(f"每日群成员全量同步任务结束: {synced}/{total}")
    except Exception:
        logger.exception("成员同步任务异常终止")
        raise  # 交给 runner 统一记「定时任务失败」日志
    finally:
        await api.close()
