#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: sync_task.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: 企微群聊聊天记录每日采集任务
#        由 Asyncz 调度器触发（每日凌晨 1:00）
#        主流程：
#        1. 初始化 SDK + API + Decryptor + Fetcher + Persister
#        2. 查询 last_seq（断点续拉）
#        3. 计算目标日期（前一天 + 补拉缺失日期）
#        4. 拉取 → 解密 → 验证群成员 → 过滤 → 分组
#        5. 按天+群维度 upsert → 标记采集完成

import os
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import AsyncSessionLocal
from app.models.file_record import FileRecord
from app.repositories.chat_record import CollectionTrackerRepository
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_image_service import ChatImageMeta, resolve_image_meta
from scheduler.chat_sync.crypto import RSADecryptor
from scheduler.chat_sync.decryptor import MessageDecryptor
from scheduler.chat_sync.fetcher import ChatFetcher
from scheduler.chat_sync.persister import ChatPersister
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

# 补拉窗口（天）
_BACKFILL_WINDOW_START = 5  # 往前检查到今天-5
_BACKFILL_WINDOW_END = 2  # 到今天-2


def _load_config() -> None:
    """
    从环境变量加载配置（惰性加载，首次使用时初始化）

    :return: None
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
    id="daily_chat_sync",
    name="每日企微群聊记录采集",
    hour="1",
    minute="0",
    needs_db=False,  # 任务体按 DB 片段自管短 session（用时借、不用即还），不再用 runner 注入的全程 session
    mistrigger_grace_time=3600,  # 1 小时 misfire 宽限: 长任务(拉取+解密+图片+upsert)延迟超 5min 全局默认时不丢弃
)
async def daily_chat_sync(ctx: TaskContext) -> None:
    """
    每日群聊记录采集任务（Asyncz 入口）

    流程：
    1. 加载配置、初始化依赖
    2. 查询 last_seq 和缺失日期
    3. 拉取+解密+过滤+分组
    4. 持久化

    DB session 由任务体按片段自管（AsyncSessionLocal 开短 session，用时借、不用即还）；
    SDK/RSA/api 生命周期由任务体管理。needs_db=False，ctx.db 不使用。

    :param ctx: 任务运行上下文（db 未使用）
    :type ctx: TaskContext
    :return: None
    """
    logger.info("=" * 60)
    logger.info("开始每日群聊记录采集任务")
    logger.info("=" * 60)

    # ── 1. 加载配置 ──
    _load_config()

    if not _verify_config():
        logger.error("配置验证失败，跳过本次采集")
        return

    session_factory = AsyncSessionLocal

    # 预声明 api，供 finally 安全引用
    api: Optional[WeworkAPI] = None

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
        )

        persister = ChatPersister(session_factory)

        # ── 2. 查询 last_seq 和缺失日期（短 session，用完即还） ──
        # 注意：企微 SDK 的 GetChatData 只支持向前拉取，不支持往低 seq 回退游标。
        # 因此始终用全局 max(last_seq) 作为起始 seq，缺失日期的消息无法通过 seq 回退恢复。
        today = today_cst()
        async with session_factory() as s:
            tracker_repo = CollectionTrackerRepository(s)
            last_seq = await tracker_repo.get_last_seq()
            target_dates = await _build_target_dates_async(today, tracker_repo)

        logger.info(f"当前 last_seq={last_seq}")

        if not target_dates:
            logger.info("没有需要采集的日期")
            return

        logger.info(f"目标日期: {[d.isoformat() for d in target_dates]}")

        # ── 3. 拉取 + 处理 ──
        messages_by_date, latest_seq = await fetcher.fetch_day(
            last_seq=last_seq,
            collect_targets=target_dates,
        )

        # ── 4. 持久化 ──
        if messages_by_date:
            # 阶段A: 事务外解析 image 消息元数据 (DB 预检跨批去重 + 批内去重, 杜绝孤儿 COS 对象)
            image_metas = await _resolve_image_metas(session_factory, sdk, messages_by_date)

            date_counts = await persister.persist_by_date(
                messages_by_date=messages_by_date,
                last_seq=latest_seq,
                image_metas=image_metas,
                today=today,
            )

            logger.info(f"采集完成: {len(date_counts)} 个日期, 共 {sum(date_counts.values())} 条消息")

        # ── 5. 全量外部群成员同步 ──
        try:
            await fetcher.sync_all_known_members()
        except Exception:
            logger.exception("全量成员同步异常，不影响采集主流程")

    except Exception:
        logger.exception("采集任务异常终止")
        raise  # 交给 runner 统一记「定时任务失败」日志
    finally:
        if api is not None:
            await api.close()

    logger.info("=" * 60)
    logger.info("每日群聊记录采集任务结束")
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


async def _build_target_dates_async(today: date, tracker_repo: CollectionTrackerRepository) -> List[date]:
    """
    构建需要采集的目标日期列表（异步版本）

    包含启动当天 today（捕获跨日边界的凌晨段消息）、前一天、以及补拉窗口内的缺失日期，
    三者去重后降序排序。

    :param today: 今天的日期
    :param tracker_repo: 采集进度 repository
    :return: 目标日期列表（降序）
    :rtype: List[date]
    """
    targets: List[date] = []

    # 启动当天：捕获跨日边界的凌晨段消息（避免被 _group_by_date 的 not_in_target 丢弃）
    targets.append(today)
    logger.debug(f"_build_target_dates: today={today}")

    # 前一天
    yesterday = today - timedelta(days=1)
    targets.append(yesterday)
    logger.debug(f"_build_target_dates: yesterday={yesterday}")

    # 补拉窗口
    missing_dates = await tracker_repo.get_missing_dates(today)
    logger.debug(f"_build_target_dates: missing_dates={missing_dates}")
    for d in missing_dates:
        if d not in targets:
            targets.append(d)

    targets.sort(reverse=True)
    logger.debug(f"_build_target_dates: final targets={targets}")
    return targets
