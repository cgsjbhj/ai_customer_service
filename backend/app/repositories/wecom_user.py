#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: wecom_user.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: 企微外部用户 Repository — 封装 WecomExternalUser 的数据访问

from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.expression import BinaryExpression

from app.models.wecom_user import WecomExternalUser
from app.repositories.base import BaseRepository


def map_user_type(uid: str, member: Dict, target_userid: str) -> int:
    """
    根据 userid 和 member.type 映射 user_type

    :param uid: 企微用户 ID
    :type uid: str
    :param member: 群成员字典，含 type 字段
    :type member: Dict
    :param target_userid: 目标机器人 userid
    :type target_userid: str
    :return: 用户类型 (1=机器人, 2=员工, 3=客户, 4=未知)
    :rtype: int
    """
    if uid == target_userid:
        return 1
    member_type = member.get("type")
    if member_type == 1:
        return 2
    elif member_type == 2:
        return 3
    return 4


class WecomExternalUserRepository(BaseRepository[WecomExternalUser]):
    """
    企微外部用户数据访问层

    提供批量按 wx_user_id 查询、整群批量 upsert、兜底占位、分页列表等操作。
    编辑/删除复用 BaseRepository 基类（update / delete / delete_by_id）。
    """

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(WecomExternalUser, db)

    async def batch_get_by_wx_user_ids(self, wx_user_ids: List[str]) -> Dict[str, WecomExternalUser]:
        """
        按 wx_user_id 列表批量查询（经 ActiveQuery 自动过滤逻辑删除）

        :param wx_user_ids: 企微用户 ID 列表
        :type wx_user_ids: List[str]
        :return: wx_user_id → 模型实例 的映射
        :rtype: Dict[str, WecomExternalUser]
        """
        if not wx_user_ids:
            return {}
        stmt = self.query.select().where(WecomExternalUser.wx_user_id.in_(wx_user_ids))
        result = await self.db.execute(stmt)
        rows = list(result.scalars().all())
        return {row.wx_user_id: row for row in rows}

    async def _existing_wx_user_ids(self, wx_user_ids: List[str]) -> Set[str]:
        """
        批量查询已存在的 wx_user_id 集合（不过滤 is_deleted，含已逻辑删除）

        :param wx_user_ids: 企微用户 ID 列表
        :type wx_user_ids: List[str]
        :return: 已存在的 wx_user_id 集合
        :rtype: Set[str]
        """
        if not wx_user_ids:
            return set()
        stmt = select(WecomExternalUser.wx_user_id).where(WecomExternalUser.wx_user_id.in_(wx_user_ids))
        result = await self.db.execute(stmt)
        return {row[0] for row in result.all()}

    async def _existing_wx_user_records(self, wx_user_ids: List[str]) -> Dict[str, WecomExternalUser]:
        """
        批量查询已存在的完整记录（不过滤 is_deleted，含已逻辑删除）

        :param wx_user_ids: 企微用户 ID 列表
        :type wx_user_ids: List[str]
        :return: wx_user_id → 模型实例 的映射
        :rtype: Dict[str, WecomExternalUser]
        """
        if not wx_user_ids:
            return {}
        stmt = select(WecomExternalUser).where(WecomExternalUser.wx_user_id.in_(wx_user_ids))
        result = await self.db.execute(stmt)
        rows = list(result.scalars().all())
        return {row.wx_user_id: row for row in rows}

    async def bulk_upsert_from_group(
        self,
        roomid: str,
        group_name: str,
        members: List[Dict],
        target_userid: str,
        update_existing: bool = False,
    ) -> Dict[str, WecomExternalUser]:
        """
        整群成员批量写入（INSERT 新成员，可选 UPDATE 已有成员）

        先批量查表中已存在的记录（不过滤 is_deleted，含已逻辑删除）。
        已存在的记录行为由 update_existing 控制：
        - update_existing=False（默认）：跳过，不更新任何字段
        - update_existing=True：更新 name / user_type / group_name（group_id 不更新）

        user_type 映射规则（机器人优先，覆盖 member.type）：
        - userid == target_userid → 1（机器人）
        - member.type == 1 → 2（员工）
        - member.type == 2 → 3（客户）
        - 其他/缺失 → 4（未知）

        :param roomid: 企微群聊 ID（仅用于异常日志，不入库）
        :type roomid: str
        :param group_name: 群名称
        :type group_name: str
        :param members: 群成员列表，每项含 userid/type/join_time/name 等
        :type members: List[Dict]
        :param target_userid: 目标机器人 userid
        :type target_userid: str
        :param update_existing: 是否更新已有记录（默认 False）
        :type update_existing: bool
        :return: wx_user_id → 模型实例 的映射（含已存在与新插入）
        :rtype: Dict[str, WecomExternalUser]
        """
        # 收集所有 userid
        all_userids: List[str] = []
        for m in members:
            uid = m.get("userid", "")
            if uid:
                all_userids.append(uid)

        if not all_userids:
            return {}

        # 批量查表中已有的完整记录（含已删除，用于判重和 UPDATE）
        existing_records: Dict[str, WecomExternalUser] = await self._existing_wx_user_records(all_userids)
        existing_userid_set: Set[str] = set(existing_records.keys())

        # 初始 result_map 仅包含活跃记录（过滤 is_deleted=1，与调用方约定一致）
        active_records = await self.batch_get_by_wx_user_ids(all_userids)
        result_map: Dict[str, WecomExternalUser] = dict(active_records)
        inserted_map: Dict[str, WecomExternalUser] = {}

        for m in members:
            uid = m.get("userid", "")
            if not uid:
                continue

            user_type = map_user_type(uid, m, target_userid)

            if uid not in existing_userid_set:
                # ── 新成员 INSERT ──
                join_time = m.get("join_time", 0)
                if isinstance(join_time, (int, float)) and join_time < 1e11:
                    join_time = int(join_time * 1000)

                record = WecomExternalUser(
                    wx_user_id=uid,
                    user_type=user_type,
                    group_name=group_name,
                    name=m.get("name", uid),
                    group_id=0,
                    join_time=int(join_time) if join_time else 0,
                )
                self.db.add(record)
                inserted_map[uid] = record
            elif update_existing:
                # ── 已有成员 UPDATE ──
                record = existing_records[uid]
                record.name = m.get("name", uid)
                record.user_type = user_type
                record.group_name = group_name
                # group_id 不更新
                # 更新后的记录（含恢复已删除记录）也应出现在 result_map 中
                result_map[uid] = record

        if inserted_map:
            await self.db.flush()
            for rec in inserted_map.values():
                await self.db.refresh(rec)

        # 合并已存在和新插入的映射
        result_map.update(inserted_map)
        return result_map

    async def ensure_placeholder(self, wx_user_id: str) -> WecomExternalUser:
        """
        兜底插入占位记录

        若 wx_user_id 已存在（含已逻辑删除），直接返回现有记录；
        否则插入 user_type=4（未知）、name=wx_user_id 的占位记录。

        :param wx_user_id: 企微用户 ID
        :type wx_user_id: str
        :return: 模型实例
        :rtype: WecomExternalUser
        """
        # 不经过 ActiveQuery 过滤，检查所有记录（含已删除）
        stmt = select(WecomExternalUser).where(WecomExternalUser.wx_user_id == wx_user_id)
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing is not None:
            return existing

        record = WecomExternalUser(
            wx_user_id=wx_user_id,
            user_type=4,
            group_name="",
            name=wx_user_id,
            group_id=0,
            join_time=0,
        )
        self.db.add(record)
        await self.db.flush()
        await self.db.refresh(record)
        return record

    async def list_paginated(
        self,
        page: int = 1,
        page_size: int = 20,
        user_type: Optional[int] = None,
        name: Optional[str] = None,
        group_name: Optional[str] = None,
        group_id: Optional[int] = None,
    ) -> Tuple[List[WecomExternalUser], int]:
        """
        分页查询外部用户（经 ActiveQuery 自动过滤逻辑删除）

        支持按 user_type / group_id 精确过滤，name / group_name ILIKE 模糊搜索，
        按 id.desc() 排序。

        :param page: 页码，从 1 开始
        :type page: int
        :param page_size: 每页条数
        :type page_size: int
        :param user_type: 用户类型精确过滤（可选）
        :type user_type: Optional[int]
        :param name: 用户名称模糊搜索（可选，ILIKE）
        :type name: Optional[str]
        :param group_name: 群名称模糊搜索（可选，ILIKE）
        :type group_name: Optional[str]
        :param group_id: 租户 ID 精确过滤（可选）
        :type group_id: Optional[int]
        :return: (当前页记录列表, 总数)
        :rtype: Tuple[List[WecomExternalUser], int]
        """
        # 构造查询条件
        conditions: List[BinaryExpression] = []
        if user_type is not None:
            conditions.append(WecomExternalUser.user_type == user_type)
        if group_id is not None:
            conditions.append(WecomExternalUser.group_id == group_id)
        if name:
            conditions.append(WecomExternalUser.name.ilike(f"%{name}%"))
        if group_name:
            conditions.append(WecomExternalUser.group_name.ilike(f"%{group_name}%"))

        # 使用 ActiveQuery 的 base select 构造查询
        base_stmt = self.query.select()

        for cond in conditions:
            base_stmt = base_stmt.where(cond)

        # 使用 ActiveQuery 的 count_stmt 统计总数（自动过滤 is_deleted）
        count_stmt = self.query.count_stmt()
        for cond in conditions:
            count_stmt = count_stmt.where(cond)

        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar_one()

        # 排序 & 分页
        stmt = base_stmt.order_by(WecomExternalUser.id.desc()).offset((page - 1) * page_size).limit(page_size)

        items = list((await self.db.execute(stmt)).scalars().all())
        return items, total
