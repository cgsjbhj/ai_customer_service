#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: sync_task.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 企微群聊聊天记录增量采集任务（原每日采集 daily_chat_sync 高频化改造）
#        由 Asyncz 调度器按 interval 触发（默认每 5 分钟，CHAT_SYNC_INTERVAL_MINUTES 可配）
#        主流程：
#        1. 初始化 SDK + API + Decryptor + Fetcher + Persister + Publisher
#        2. 查询 last_seq（断点续拉）
#        3. 拉取 → 解密 → 验证群成员 → 过滤 → 分组
#        4. 按天+群维度 upsert → 发布增量事件 → 收尾翻尾（历史日期 partial → success）
#        全量成员同步已拆出为独立每日任务（scheduler/chat_sync/member_sync.py）

import os
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Set

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.file_record import FileRecord
from app.repositories.chat_record import CollectionTrackerRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_image_service import ChatImageMeta, resolve_image_meta
from scheduler.chat_sync.crypto import RSADecryptor
from scheduler.chat_sync.decryptor import MessageDecryptor
from scheduler.chat_sync.fetcher import ChatFetcher
from scheduler.chat_sync.increment_publisher import IncrementPublisher
from scheduler.chat_sync.persister import ChatPersister
from scheduler.chat_sync.room_detail_cache import RoomDetailCache
from scheduler.chat_sync.sdk_wrapper import SDKManager
from scheduler.chat_sync.wework_api import WeworkAPI
from scheduler.registry import task
from scheduler.runner import TaskContext
from utils.logger_setup import logger
from utils.time_utils import today_cst

# ── 配置 ──────────────────────────────────────────


@dataclass
class _Config:
    """企微群聊采集配置"""

    corpid: str = ""
    contact_secret: str = ""
    corp_secret: str = ""
    rsa_key_path: str = ""
    sdk_lib_path: str = ""
    target_userid: str = "maiyun"


_config = _Config()


def _load_config() -> None:
    """
    从环境变量加载配置（惰性加载，首次使用时初始化）

    :return: None
    :rtype: None
    """
    _config.corpid = os.getenv("WEWORK_CORPID", "")
    _config.contact_secret = os.getenv("WEWORK_CONTACT_SECRET", "")
    _config.corp_secret = os.getenv("WEWORK_CORP_SECRET", "")
    _config.rsa_key_path = os.getenv("WEWORK_RSA_PRIVATE_KEY_PATH", "")
    _config.sdk_lib_path = os.getenv("WEWORK_SDK_LIB_PATH", "")
    _config.target_userid = os.getenv("WEWORK_TARGET_USERID", "maiyun")

    if not _config.corpid:
        logger.warning("企微配置未完全设置: WEWORK_CORPID 缺失")
    if not _config.rsa_key_path:
        logger.warning("RSA 私钥路径未设置: WEWORK_RSA_PRIVATE_KEY_PATH 缺失")


# ── 任务入口 ─────────────────────────────────────────


@task(
    id="incremental_chat_sync",
    name="企微群聊记录增量采集",
    trigger="interval",
    minutes=max(1, settings.CHAT_SYNC_INTERVAL_MINUTES),
    needs_db=False,  # 任务体按 DB 片段自管短 session（用时借、不用即还），不用 runner 注入的全程 session
)
async def incremental_chat_sync(ctx: TaskContext) -> None:
    """
    企微群聊记录增量采集任务（Asyncz interval 入口）

    流程：
    1. 加载配置、初始化依赖
    2. 查询 last_seq（断点续拉，重启/漏触发期间的消息由游标自动补齐）
    3. 逐批拉取+解密+过滤+分组，每批持久化成功后发布增量事件（async generator 逐批消费）
    4. 收尾翻尾：历史日期 partial → success（高频化后静默日不再有「次日重采翻转」路径）

    DB session 由任务体按片段自管（AsyncSessionLocal 开短 session，用时借、不用即还）；
    SDK/RSA/api/publisher 生命周期由任务体管理。needs_db=False，ctx.db 不使用。

    :param ctx: 任务运行上下文（db 未使用）
    :type ctx: TaskContext
    :return: None
    :rtype: None
    """
    logger.info("=" * 60)
    logger.info("开始企微群聊记录增量采集任务")
    logger.info("=" * 60)

    # ── 1. 加载配置 ──
    _load_config()

    if not _verify_config():
        logger.error("配置验证失败，跳过本次采集")
        return

    session_factory = AsyncSessionLocal

    # 预声明 api / publisher，供 finally 安全引用
    api: Optional[WeworkAPI] = None
    publisher: Optional[IncrementPublisher] = None

    try:
        # SDK Manager — 可能因 macOS .so 不可用而优雅降级
        sdk = SDKManager(
            lib_path=_config.sdk_lib_path,
            corpid=_config.corpid,
            secret=_config.contact_secret,
        )
        if not sdk.load():
            logger.warning("C-SDK .so 加载失败，跳过本次采集")
            return
        ret = sdk.init_sdk()
        if ret != 0 or not sdk.is_available:
            logger.error("C-SDK Init 失败 (errcode=%d)，跳过本次采集", ret)
            return

        # RSA 解密器
        rsa_decryptor = RSADecryptor(private_key_path=_config.rsa_key_path)
        try:
            rsa_decryptor.load_private_key()
        except FileNotFoundError:
            logger.error("RSA 私钥文件不存在: %s", _config.rsa_key_path)
            return

        decryptor = MessageDecryptor(sdk=sdk, rsa_decryptor=rsa_decryptor)

        api = WeworkAPI(corpid=_config.corpid, corp_secret=_config.corp_secret)
        if not api.is_configured:
            logger.warning("企微 API 未配置，群验证将跳过")

        fetcher = ChatFetcher(
            sdk=sdk,
            decryptor=decryptor,
            api=api,
            target_userid=_config.target_userid,
            session_factory=session_factory,
            room_detail_cache=RoomDetailCache(),
        )

        persister = ChatPersister(session_factory)
        publisher = IncrementPublisher()

        # ── 2. 查询 last_seq（短 session，用完即还） ──
        # 注意：企微 SDK 的 GetChatData 只支持向前拉取，不支持往低 seq 回退游标。
        # 因此始终用全局 max(last_seq) 作为起始 seq，拉取到的全部新消息按 msgtime 自然分天入库，
        # 不做目标日期过滤（避免跨日边界凌晨消息被丢弃而 seq 已推进导致永久丢失）。
        today = today_cst()
        async with session_factory() as s:
            tracker_repo = CollectionTrackerRepository(s)
            last_seq = await tracker_repo.get_last_seq()

        logger.info(f"当前 last_seq={last_seq}")

        # ── 3. 逐批拉取 + 解密 + 分组 + 持久化 + 发布 ──
        collected_dates: Set[date] = set()
        total_msgs = 0
        total_events = 0
        async for batch_msgs, batch_seq in fetcher.fetch_day(last_seq=last_seq):
            # 阶段A: 事务外解析本批 image 消息元数据 (DB 预检跨批去重 + 批内去重, 杜绝孤儿 COS 对象)
            image_metas = await _resolve_image_metas(session_factory, sdk, batch_msgs)

            date_counts = await persister.persist_by_date(
                messages_by_date=batch_msgs,
                last_seq=batch_seq,
                image_metas=image_metas,
                today=today,
            )

            collected_dates.update(date_counts.keys())
            batch_total = sum(date_counts.values())
            total_msgs += batch_total
            logger.info(f"本批采集完成: {len(date_counts)} 个日期, {batch_total} 条消息")

            # 持久化成功后发布增量事件（发布失败不阻断采集，见 IncrementPublisher）
            total_events += await publisher.publish_batch(batch_msgs, batch_seq)

        if total_msgs > 0:
            logger.info(f"采集完成: 累计 {len(collected_dates)} 个日期, {total_msgs} 条消息, {total_events} 条增量事件")

        # ── 4. 收尾翻尾：历史日期 partial → success ──
        # 高频化后跨日批次不再必然包含昨日消息（静默日），读取端（03:00 报告）按
        # success 过滤会漏整天；游标已保证此刻该拉的消息全部落库，翻尾安全。
        async with session_factory() as s:
            tracker_repo = CollectionTrackerRepository(s)
            flipped = await tracker_repo.flip_past_dates_to_success(today)
            await s.commit()
        if flipped:
            logger.info(f"翻尾完成: {flipped} 个历史日期 partial → success")

    except Exception:
        logger.exception("采集任务异常终止")
        raise  # 交给 runner 统一记「定时任务失败」日志
    finally:
        if publisher is not None:
            await publisher.close()
        if api is not None:
            await api.close()

    logger.info("=" * 60)
    logger.info("企微群聊记录增量采集任务结束")
    logger.info("=" * 60)


async def _resolve_image_metas(
    session_factory: "async_sessionmaker[AsyncSession]",
    sdk: SDKManager,
    messages_by_date: Dict[date, List[Dict[str, Any]]],
) -> Dict[str, ChatImageMeta]:
    """
    事务外解析本批 image 消息元数据: DB 预检去重 + 批内去重 + 下载上传

    先按本批所有 image md5 批量预检 DB (跨批去重), 命中则复用既有 file_record 跳过下载上传;
    再逐条经 resolve_image_meta (批内同 md5 复用), 仅对确属新图调 download_and_upload。
    杜绝重复图各自上传产生孤儿 COS 对象。

    DB 预检开短 session (只读, 用完即还); 下载上传为网络 IO, 在 session 外执行, 不持有连接。

    :param session_factory: 异步 session 工厂 (只读预检)
    :type session_factory: async_sessionmaker[AsyncSession]
    :param sdk: 已初始化的企微 C-SDK 管理器
    :type sdk: SDKManager
    :param messages_by_date: 按日期分组的消息
    :type messages_by_date: Dict[date, List[Dict[str, Any]]]
    :return: msgid → ChatImageMeta (供 persist_by_date 事务内登记)
    :rtype: Dict[str, ChatImageMeta]
    """
    image_md5s: List[str] = list(
        {
            msg.get("md5sum")
            for messages in messages_by_date.values()
            for msg in messages
            if msg.get("msgtype") == "image" and msg.get("md5sum")
        }
    )
    # 只读预检: 开短 session 跨批去重查表, 用完即还 (不持有连接做后续网络 IO)
    async with session_factory() as s:
        existing_records: List[FileRecord] = await FileRecordRepository(s).find_existing_by_md5s(image_md5s)
        existing_by_md5: Dict[str, FileRecord] = {fr.file_md5: fr for fr in existing_records}
    uploaded_by_md5: Dict[str, ChatImageMeta] = {}
    image_metas: Dict[str, ChatImageMeta] = {}
    for messages in messages_by_date.values():
        for msg in messages:
            if msg.get("msgtype") != "image":
                continue
            meta: Optional[ChatImageMeta] = await resolve_image_meta(sdk, msg, existing_by_md5, uploaded_by_md5)
            if meta is not None:
                image_metas[msg.get("msgid", "")] = meta
    return image_metas


# ── 辅助函数 ─────────────────────────────────────────


def _verify_config() -> bool:
    """
    验证必要配置是否齐全

    :return: True 表示配置可用
    :rtype: bool
    """
    if not _config.corpid:
        logger.error("缺少配置: WEWORK_CORPID")
        return False

    # RSA 私钥在 C-SDK 层面必须
    if not _config.rsa_key_path:
        logger.error("缺少配置: WEWORK_RSA_PRIVATE_KEY_PATH")
        return False
    return True
