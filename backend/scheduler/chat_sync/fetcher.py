#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: fetcher.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 采集编排入口
#        主循环：从 last_seq 递增拉取 → 解密 → 提取 roomid → 验证群成员 → 过滤消息
#        内置 500ms 分批间隔满足 2000 次/分钟限频

import asyncio
from collections import defaultdict
from datetime import date, datetime
from typing import Any, AsyncGenerator, Dict, List, Optional, Set, Tuple, Union

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.wecom_user import WecomExternalUserRepository, map_user_type
from scheduler.chat_sync.decryptor import MessageDecryptor
from scheduler.chat_sync.sdk_wrapper import SDKManager
from scheduler.chat_sync.wework_api import WeworkAPI
from utils.logger_setup import logger
from utils.time_utils import CST

# 限频控制
_BATCH_INTERVAL_SEC = 0.5  # 500ms
_BATCH_SIZE = 500


class ChatFetcher:
    """
    聊天记录采集编排器

    流程：
    1. 从 CollectionTrackerRepository 获取 last_seq（或 0）
    2. 循环调 SDKManager.GetChatData(seq, 500) 增量拉取
    3. 解密 + 构建 roomid 集合
    4. 对新 roomid 调外部群详情 API 解析群元数据（dict 或 False 统一缓存）
    5. 过滤出所有群聊的 text/image 消息
    6. 按日期分组返回

    注意：fetcher 只负责采集和验证，不负责持久化
    """

    def __init__(
        self,
        sdk: SDKManager,
        decryptor: MessageDecryptor,
        api: WeworkAPI,
        target_userid: str,
        session_factory: "Optional[async_sessionmaker[AsyncSession]]" = None,
        batch_size: int = _BATCH_SIZE,
        batch_interval: float = _BATCH_INTERVAL_SEC,
    ) -> None:
        """
        :param sdk: 已初始化的 SDKManager 实例
        :param decryptor: 消息解密器
        :param api: 企微 REST API 客户端
        :param target_userid: 目标用户 userid (当前: maiyun)
        :param session_factory: 异步 session 工厂（可选，注入后用于发送者查表补录按需开短 session）
        :param batch_size: 每批拉取消息数 (默认 500)
        :param batch_interval: 两批次间隔秒数 (默认 0.5)
        """
        self._sdk = sdk
        self._decryptor = decryptor
        self._api = api
        self._target_userid = target_userid
        self._batch_size = batch_size
        self._batch_interval = batch_interval

        # 异步 session 工厂：发送者查表补录按需开短 session（用时借、不用即还），
        # 避免在 SDK 长拉取阶段持有 idle 连接被对端回收（connection reset by peer）。
        self._session_factory = session_factory

        # 缓冲
        self._known_roomids: Set[str] = set()
        """本批出现过的所有群 roomid 集合（不再限定客户群/含机器人）"""
        self._room_name_map: Dict[str, str] = {}
        """roomid → room_name 映射（尽力而为，缺失时消息 room_name 为空）"""
        self._room_detail_cache: Dict[str, Union[Dict[str, Any], bool]] = {}
        """roomid → get_group_detail 结果缓存（dict 或 False），同批次内复用"""

    # ── 公开入口 ───────────────────────────────────────

    async def fetch_day(
        self,
        last_seq: int,
    ) -> AsyncGenerator[Tuple[Dict[date, List[Dict[str, Any]]], int], None]:
        """
        采集入口：按 seq 增量拉取新消息，逐批解密 + 过滤 + 分组后 yield

        每批 SDK 拉取（约 500 条）解密后立即做群验证 + 发送者解析 + 按日期分组，
        随即 yield (batch_messages_by_date, current_seq)，供调用方逐批持久化，
        不在内存中积累全部消息。群/发送者缓存（_room_detail_cache 等实例属性）跨批复用。

        SDK 基于 last_seq 增量拉取，拉到的消息天然只属于「上次游标之后」的新消息，
        其归属日历日期由 msgtime（东八区）自然决定，不做任何目标日期过滤——
        跨日边界的凌晨消息也会按 msgtime 归当天并全部入库。

        :param last_seq: 起始 seq（0 表示全量拉取，仅首次）
        :yield: (batch_messages_by_date, current_seq) — 本批 date → 格式化消息列表, 当前累计最大 seq
        :rtype: AsyncGenerator[Tuple[Dict[date, List[Dict[str, Any]]], int], None]
        """
        logger.info(f"开始采集: last_seq={last_seq}")

        seq = last_seq
        has_more = True
        batch_no = 0
        total_decrypted = 0

        while has_more:
            batch_no += 1
            logger.info(f"批次 {batch_no}: seq={seq}")

            raw_data, resp_seq = self._fetch_raw(seq)
            if not raw_data:
                break

            new_seq = seq

            # 解密本批数据
            batch_decrypted: List[Dict[str, Any]] = []
            for item in raw_data:
                msg = self._decryptor.decrypt_raw_item(item)
                if msg is None:
                    continue
                batch_decrypted.append(msg)

                item_seq = item.get("seq", 0)
                if isinstance(item_seq, int) and item_seq > new_seq:
                    new_seq = item_seq

            # 检查是否有更多数据（本批返回满时 SDK 可能还有后续页）
            has_more = len(raw_data) >= self._batch_size

            # seq 前进优先级：SDK 响应 seq > max(item.seq) > 保持不变（无新数据）
            if isinstance(resp_seq, int) and resp_seq > seq:
                seq = resp_seq
            elif new_seq > seq:
                seq = new_seq
            else:
                has_more = False

            # 本批有解密成功的消息才做群验证 + 发送者解析 + 分组，有结果则 yield
            if batch_decrypted:
                total_decrypted += len(batch_decrypted)

                # 构建已知群集合
                await self._ensure_known_rooms(batch_decrypted)

                # 发送者查表补录（解析 from_user → (name, user_type) 映射）
                sender_map = await self._resolve_senders(batch_decrypted)

                # 按日期分组（按 msgtime 自然分天，不做目标日期过滤）
                batch_result = self._group_by_date(batch_decrypted, sender_map)
                if batch_result:
                    yield batch_result, seq

            if has_more and self._batch_interval > 0:
                await asyncio.sleep(self._batch_interval)

        if total_decrypted == 0:
            logger.info("无新消息")
        else:
            logger.info(f"采集结束: 共解密 {total_decrypted} 条消息")

    # ── 拉取 ──────────────────────────────────────────

    def _fetch_raw(self, seq: int) -> Tuple[List[Dict[str, Any]], int]:
        """
        调用 SDKManager.GetChatData 拉取一批原始消息。

        :param seq: 起始 seq
        :return: (chatdata 列表, SDK 响应中的 seq 字段)
        :rtype: Tuple[List[Dict[str, Any]], int]
        """
        try:
            logger.info(f"拉取消息: seq={seq}, limit={self._batch_size}")
            raw_result = self._sdk.get_chat_data(seq=seq, limit=self._batch_size)
            if raw_result is False:
                return [], seq
            logger.info(f"拉取完成: seq={seq}")
        except Exception:
            logger.exception(f"拉取消息失败: seq={seq}")
            return [], seq
        resp_seq: int = raw_result.get("seq", seq)
        return raw_result.get("chatdata", []), resp_seq

    # ── 群验证 ─────────────────────────────────────────

    async def _ensure_known_rooms(self, msgs: List[Dict[str, Any]]) -> None:
        """
        收集本批出现的所有群，并对未缓存的群调群详情 API 解析元数据
        群详情结果（dict 或 False，含异常路径）统一缓存进 _room_detail_cache；
        成功时回填 _room_name_map；不再以"客户群且包含 target_userid"作为放行门槛。

        :param msgs: 解密后的消息列表
        :type msgs: List[Dict[str, Any]]
        :return: None
        :rtype: None
        """
        # 收集本批所有非空 roomid，全部计入已知群（放开为"所有群聊"）
        all_roomids: Set[str] = set()
        for msg in msgs:
            roomid = msg.get("roomid", "")
            if roomid:
                all_roomids.add(roomid)

        self._known_roomids.update(all_roomids)

        # 仅对未缓存的群调群详情接口（结果 dict 或 False 统一缓存，异常也缓存 False）
        new_roomids = all_roomids - set(self._room_detail_cache.keys())
        if not new_roomids:
            return

        logger.info(f"发现 {len(new_roomids)} 个新 roomid，正在获取群元数据")

        for roomid in new_roomids:
            try:
                group_detail = await self._api.get_group_detail(chat_id=roomid, need_name=1)
                if group_detail is False:
                    logger.info(f"群 {roomid} 群详情获取失败（非客户群/已解散/跨企业），本批按未知处理")
                else:
                    room_name = group_detail.get("name", "") or ""
                    if room_name:
                        self._room_name_map[roomid] = room_name
                        logger.info(f"群 {roomid} ({room_name}) 群详情获取成功")
                    else:
                        logger.info(f"群 {roomid} 群详情获取成功")
            except Exception:
                group_detail = False
                logger.warning(f"获取群 {roomid} 群详情异常，本批按未知处理")

            # dict 或 False 统一缓存，避免同批对失败群重复调 API（见 design D5）
            self._room_detail_cache[roomid] = group_detail

            # API 限频：每个请求间隔至少 50ms (300ms 绰绰有余)
            await asyncio.sleep(0.3)

        logger.info(f"群元数据解析完成: 本批新增 {len(new_roomids)} 个, 已知累计 {len(self._known_roomids)} 个")

    # ── 发送者解析（查表 + 补录） ──────────────────────────

    async def _resolve_senders(self, msgs: List[Dict[str, Any]]) -> Dict[str, Tuple[str, int]]:
        """
        批量解析发送者身份

        收集本批次所有 from_user，批量查表；
        未命中的按 roomid 分组，逐 roomid 调 get_group_detail 整群补录；
        仍找不到的兜底插占位记录。
        同 roomid 只调一次 get_group_detail（缓存复用）；缓存为 False
        （非客户群/已解散/跨企业/上次调用异常）时不再调 API，未命中发送者
        直接兜底 (uid, 4)。

        :param msgs: 解密后的消息列表
        :type msgs: List[Dict[str, Any]]
        :return: wx_user_id → (name, user_type) 映射
        :rtype: Dict[str, Tuple[str, int]]
        """
        if self._session_factory is None:
            logger.warning("未注入数据库 session，跳过发送者解析")
            return {}

        # 收集本批次所有 from
        from_userids: Set[str] = set()
        for msg in msgs:
            uid = msg["from"]
            if uid:
                from_userids.add(uid)

        if not from_userids:
            return {}

        logger.info(f"正在解析 {len(from_userids)} 个发送者身份")

        result_map: Dict[str, Tuple[str, int]] = {}
        # 按需开短 session：查表 + 整群补录 + 兜底统一为一个短事务提交，
        # 避免复用跨 SDK 长拉取阶段被对端回收的 idle 连接（connection reset by peer）。
        async with self._session_factory() as s:
            repo = WecomExternalUserRepository(s)

            # 批量查表
            existing_map = await repo.batch_get_by_wx_user_ids(list(from_userids))

            # 填充命中表记录的
            for uid, record in existing_map.items():
                result_map[uid] = (record.name, record.user_type)

            # 未命中的 userid，按 roomid 分组
            missed_userids = from_userids - set(existing_map.keys())
            if not missed_userids:
                return result_map

            # 按 roomid 分组统计未命中
            roomid_missed: Dict[str, Set[str]] = defaultdict(set)
            for msg in msgs:
                uid = msg["from"]
                roomid = msg.get("roomid", "")
                if uid in missed_userids and roomid:
                    roomid_missed[roomid].add(uid)

            # 逐 roomid 调 get_group_detail 补录
            for roomid, uids in roomid_missed.items():
                group_name = self._room_name_map.get(roomid, "")

                try:
                    # 优先从缓存获取群详情
                    if roomid in self._room_detail_cache:
                        group_detail = self._room_detail_cache[roomid]
                    else:
                        group_detail = await self._api.get_group_detail(chat_id=roomid, need_name=1)
                        self._room_detail_cache[roomid] = group_detail
                        await asyncio.sleep(0.3)

                    # 群详情为 False（非客户群/已解散/跨企业/上次调用异常）：
                    # 显式跳过，不再重复调 get_group_detail，未命中发送者直接兜底 (uid, 4)
                    if group_detail is False:
                        for uid in uids:
                            result_map[uid] = (uid, 4)
                        continue

                    members = group_detail.get("member_list", [])
                    detail_group_name = group_detail.get("name", "") or group_name or ""
                    if detail_group_name and not group_name:
                        self._room_name_map[roomid] = detail_group_name

                    # 整群未入库成员批量入库（入表结果不用来构建 result_map，
                    # 后续直接用 get_group_detail 的 member_list 最新名称覆盖）
                    await repo.bulk_upsert_from_group(
                        roomid=roomid,
                        group_name=detail_group_name,
                        members=members,
                        target_userid=self._target_userid,
                    )

                    # 用 get_group_detail 的 member_list 最新名称覆盖 result_map
                    # 使该 room 中所有发送者的名称都来自企微 API，而非可能过期的 DB 记录
                    for member in members:
                        member_uid = member.get("userid", "")
                        if member_uid in from_userids:
                            member_name = member.get("name", "") or member_uid
                            result_map[member_uid] = (
                                member_name,
                                map_user_type(member_uid, member, self._target_userid),
                            )

                    # 不在 member_list 中的发送者（已退群等），兜底
                    missed_in_room = uids - {m.get("userid", "") for m in members}
                    for uid in missed_in_room:
                        placeholder = await repo.ensure_placeholder(uid)
                        result_map[uid] = (placeholder.name, placeholder.user_type)

                except Exception:
                    logger.warning(f"解析 roomid={roomid} 发送者失败，跳过补录")
                    for uid in uids:
                        result_map[uid] = (uid, 4)

            await s.commit()

        logger.info(f"发送者解析完成: 共 {len(result_map)} 个")
        return result_map

    # ── 全量成员同步 ────────────────────────────────────

    async def sync_all_known_members(self) -> None:
        """
        全量同步已知群的所有成员到 wecom_external_users 表

        遍历所有出现过的群（_known_roomids），对每个 roomid 从缓存或
        调用 get_group_detail 获取群详情的 member_list，调用
        bulk_upsert_from_group(update_existing=True) 写入。
        群详情为 False（非客户群/已解散/跨企业）的群直接跳过，
        不写入 wecom_external_users。
        已存在记录同步更新 name/user_type/group_name（group_id 不更新）。

        限频 300ms，单群同步失败不中断整体流程。

        :return: None
        :rtype: None
        """
        if self._session_factory is None:
            logger.warning("未注入数据库 session，跳过全量成员同步")
            return

        if not self._api.is_configured:
            logger.info("企微 API 未配置，跳过全量成员同步")
            return

        if not self._known_roomids:
            logger.info("无已知群，跳过全量成员同步")
            return

        logger.info(f"开始全量成员同步: {len(self._known_roomids)} 个群")

        # 按需开短 session：全量成员 upsert 统一为一个短事务提交，
        # 避免持有 idle 连接被对端回收（顺带修复此前仅 flush 无 commit 的写丢失）。
        synced_count = 0
        async with self._session_factory() as s:
            repo = WecomExternalUserRepository(s)

            for roomid in sorted(self._known_roomids):
                try:
                    # 优先从缓存获取群详情
                    if roomid in self._room_detail_cache:
                        group_detail = self._room_detail_cache[roomid]
                    else:
                        group_detail = await self._api.get_group_detail(chat_id=roomid, need_name=1)
                        self._room_detail_cache[roomid] = group_detail

                    # 缓存为 False 或本次调用返回 False（非客户群/已解散/跨企业）：
                    # 跳过该群，不写入 wecom_external_users
                    if group_detail is False:
                        continue

                    members = group_detail.get("member_list", [])
                    if not members:
                        logger.debug(f"群 {roomid} member_list 为空，跳过")
                        continue

                    group_name = group_detail.get("name", "") or self._room_name_map.get(roomid, "")
                    if group_name and roomid not in self._room_name_map:
                        self._room_name_map[roomid] = group_name

                    await repo.bulk_upsert_from_group(
                        roomid=roomid,
                        group_name=group_name,
                        members=members,
                        target_userid=self._target_userid,
                        update_existing=True,
                    )
                    synced_count += 1

                except Exception:
                    logger.warning(f"同步群 {roomid} 成员失败，跳过")

                # API 限频
                await asyncio.sleep(0.3)

            await s.commit()

        logger.info(f"全量成员同步完成: 成功 {synced_count}/{len(self._known_roomids)} 个群")

    # ── 分组过滤 ───────────────────────────────────────

    def _group_by_date(
        self,
        msgs: List[Dict[str, Any]],
        sender_map: Optional[Dict[str, Tuple[str, int]]] = None,
    ) -> Dict[date, List[Dict[str, Any]]]:
        """
        将消息按日期分组，保留所有群聊（roomid 非空，单聊由 _format 必填校验排除）。

        不做目标日期过滤：SDK 增量拉取到的消息按 msgtime（东八区）自然分天全部入库，
        跨日边界的凌晨消息也归当天，避免「目标日期过滤丢弃 + seq 已推进」导致的丢消息。

        同时根据 sender_map 改写消息体：
        - `from` = 用户名称（映射命中时），userid 原值（未命中时）
        - `sender_type` = 整数 1/2/3/4（映射命中时），4（未知/缺失时）
        - `from_user` 保留原始 userid

        :param msgs: 解密后的消息列表
        :type msgs: List[Dict[str, Any]]
        :param sender_map: wx_user_id → (name, user_type) 映射
        :type sender_map: Optional[Dict[str, Tuple[str, int]]]
        :return: date → 格式化消息列表
        :rtype: Dict[date, List[Dict[str, Any]]]
        """
        grouped: Dict[date, List[Dict[str, Any]]] = defaultdict(list)
        discard = {
            "parse_fail": 0,
        }

        for msg in msgs:
            roomid = msg.get("roomid", "")

            # 按 msgtime 转日历日期（企微返回的 msgtime 是毫秒级时间戳）
            # 固定东八区归日，避免容器 UTC 时区导致日期偏移（东八区凌晨消息错归前一天）
            msgtime = msg.get("msgtime", 0)
            try:
                msg_date = datetime.fromtimestamp(msgtime / 1000, tz=CST).date()
            except (OSError, ValueError):
                discard["parse_fail"] += 1
                logger.debug(f"丢弃消息: roomid={roomid}, msgtime={msg.get('msgtime', 0)} 解析失败")
                continue

            formatted = MessageDecryptor._format(msg)
            if formatted:
                formatted["room_name"] = self._room_name_map.get(roomid, "")
                from_user: str = formatted["from_user"]

                # 发送者类型标记（整数 1/2/3/4）+ from_user_name 填充
                if from_user == self._target_userid:
                    # 机器人优先判定
                    formatted["sender_type"] = 1
                    formatted["from_user_name"] = (
                        sender_map[from_user][0] if sender_map and from_user in sender_map else self._target_userid
                    )
                elif sender_map and from_user in sender_map:
                    name, user_type = sender_map[from_user]
                    formatted["sender_type"] = user_type
                    formatted["from_user_name"] = name
                else:
                    # 映射缺失（极端情况）
                    formatted["sender_type"] = 4
                    formatted["from_user_name"] = from_user if from_user else ""

                grouped[msg_date].append(formatted)

        total = len(msgs)
        filtered = sum(len(v) for v in grouped.values())
        if total > 0:
            logger.info(f"_group_by_date: total={total}, filtered={filtered}, discard={dict(discard)}")

        return dict(grouped)
