#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: backfill_chat_images.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 线下手动补传历史聊天图片到 COS 的脚本 (复用组4 chat_image_service 两阶段)

"""
历史聊天图片回填脚本

扫描所有 chat_record_days 行, 找出 messages_json 中无 file_record_id 的 image 消息,
复用 app.services.chat_image_service 的两阶段流程:
    阶段A (事务外) resolve_image_meta: 行内 DB 预检去重 + 批内去重, 命中复用跳过下载, 未命中才
        download_and_upload 下载图片 + 上传 COS, 返回 ChatImageMeta (杜绝孤儿 COS 对象);
    阶段B (事务内) register_file_record: 按 md5sum 去重登记/复用 file_record, 回填
        file_record_id / image_url 到消息项, 由本脚本按行 commit (每行一个事务)。
msgtime 超 3 天的消息 (sdkfileid 已过期, 企微侧删除无法下载) 跳过, 并在消息项标记
image_status="expired" (design 8.2 可选标记)。

使用方式:
    .. code-block:: bash

        cd backend
        export WEWORK_CORPID=your_corpid
        export WEWORK_CONTACT_SECRET=your_contact_secret
        export WEWORK_SDK_LIB_PATH=/path/to/libWeWorkFinanceSdk_C.so
        uv run python scripts/backfill_chat_images.py
"""

import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.chat_record import ChatRecordDay
from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_image_service import (
    ChatImageMeta,
    register_file_record,
    resolve_image_meta,
)
from scheduler.chat_sync.sdk_wrapper import SDKManager
from utils.logger_setup import logger

# 企微 sdkfileid 有效期 3 天, 超过后企微侧删除, 无法下载 (单位: 毫秒)
_EXPIRE_MS: int = 3 * 86400 * 1000


@dataclass
class _Stats:
    """回填脚本统计计数 (供结束时汇总日志)"""

    scanned_rows: int = 0
    pending_images: int = 0
    success_count: int = 0
    expired_count: int = 0
    failed_count: int = 0


def _init_sdk() -> SDKManager:
    """
    从环境变量初始化企微 C-SDK 并完成加载/初始化

    :return: 已初始化 (load + init_sdk 成功) 的 SDKManager 实例
    :rtype: SDKManager
    """
    corpid: str = os.getenv("WEWORK_CORPID", "")
    secret: str = os.getenv("WEWORK_CONTACT_SECRET", "")
    lib_path: str = os.getenv("WEWORK_SDK_LIB_PATH", "")

    if not corpid or not secret or not lib_path:
        logger.error("缺少企微 SDK 环境变量: WEWORK_CORPID / WEWORK_CONTACT_SECRET / WEWORK_SDK_LIB_PATH")
        sys.exit(1)

    sdk = SDKManager(lib_path=lib_path, corpid=corpid, secret=secret)
    if not sdk.load():
        logger.error(f"C-SDK .so 加载失败: {lib_path}")
        sys.exit(1)

    ret: int = sdk.init_sdk()
    if ret != 0:
        logger.error(f"C-SDK Init 失败, 错误码: {ret}")
        sys.exit(1)

    logger.info("企微 C-SDK 初始化成功")
    return sdk


def _is_pending_image(msg: Dict[str, Any]) -> bool:
    """
    判断消息项是否为待补传的 image 消息 (msgtype=image 且尚无 file_record_id)

    :param msg: messages_json 中的单条消息项
    :type msg: Dict[str, Any]
    :return: 是待补传的 image 消息返回 True, 否则返回 False
    :rtype: bool
    """
    return msg.get("msgtype") == "image" and not msg.get("file_record_id")


async def _backfill_row(
    session: AsyncSession,
    record: ChatRecordDay,
    sdk: SDKManager,
    stats: _Stats,
) -> None:
    """
    处理单行 chat_record_days: 补传该行所有待补 image 消息, 有变更则按行 commit

    阶段A resolve_image_meta 为事务外编排 (行内 DB 预检 + 批内去重, 未命中才 download_and_upload);
    阶段B register_file_record 在事务内登记/复用 file_record 并回填消息项; 全部待补消息处理完后
    一次性 commit, 保证"每行一个事务"。msgtime 超 3 天的消息标记 image_status="expired" 后跳过。

    :param session: 数据库 session (行级事务由本函数 commit)
    :type session: AsyncSession
    :param record: 待处理的聊天记录行
    :type record: ChatRecordDay
    :param sdk: 已初始化的企微 C-SDK 管理器
    :type sdk: SDKManager
    :param stats: 统计计数 (本函数内累加)
    :type stats: _Stats
    :return: None
    :rtype: None
    """
    messages: List[Dict[str, Any]] = list(record.messages_json or [])
    changed: bool = False
    now_ms: int = int(datetime.now(timezone.utc).timestamp() * 1000)
    row_success: int = 0
    row_expired: int = 0
    row_failed: int = 0

    # 行级只读预检: 本行待补 image 的 md5 批量查 DB, 命中则复用跳过下载上传 (杜绝孤儿 COS 对象)
    row_md5s: List[str] = list(
        {
            msg.get("md5sum")
            for msg in messages
            if isinstance(msg, dict) and _is_pending_image(msg) and msg.get("md5sum")
        }
    )
    existing_records: List[FileRecord] = await FileRecordRepository(session).find_existing_by_md5s(row_md5s)
    existing_by_md5: Dict[str, FileRecord] = {fr.file_md5: fr for fr in existing_records}
    uploaded_by_md5: Dict[str, ChatImageMeta] = {}

    for msg in messages:
        if not isinstance(msg, dict) or not _is_pending_image(msg):
            continue

        stats.pending_images += 1

        try:
            msgtime_ms: int = int(msg.get("msgtime", 0) or 0)
        except (TypeError, ValueError):
            msgtime_ms = 0

        if now_ms - msgtime_ms > _EXPIRE_MS:
            msg["image_status"] = "expired"
            row_expired += 1
            stats.expired_count += 1
            changed = True
            continue

        # 阶段A: 事务外去重编排 (行内预检复用 / 批内复用 / 否则下载上传), 失败返回 None
        meta: Optional[ChatImageMeta] = await resolve_image_meta(sdk, msg, existing_by_md5, uploaded_by_md5)
        if meta is None:
            row_failed += 1
            stats.failed_count += 1
            continue

        # 阶段B: 事务内登记/复用 file_record (不 commit, 由本函数按行 commit)
        registered: Dict[str, Any] = await register_file_record(session, meta, msg)
        msg["file_record_id"] = registered["file_record_id"]
        msg["image_url"] = registered["image_url"]
        row_success += 1
        stats.success_count += 1
        changed = True

    if changed:
        record.messages_json = messages
        await session.commit()
        logger.info(
            f"行回填完成: collect_date={record.collect_date}, roomid={record.roomid}, "
            f"成功={row_success}, 过期跳过={row_expired}, 失败跳过={row_failed}"
        )


async def main() -> None:
    """
    脚本入口: 初始化 SDK → 扫描全部 chat_record_days → 逐行补传 → 汇总日志

    :return: None
    :rtype: None
    """
    sdk: SDKManager = _init_sdk()
    stats: _Stats = _Stats()

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(ChatRecordDay))
        rows: List[ChatRecordDay] = list(result.scalars().all())
        stats.scanned_rows = len(rows)

        logger.info(f"开始扫描, 共 {len(rows)} 行聊天记录")
        for record in rows:
            try:
                await _backfill_row(session, record, sdk, stats)
            except Exception:
                logger.exception(f"处理行失败: collect_date={record.collect_date}, roomid={record.roomid}")
                await session.rollback()

    logger.info(
        f"backfill 汇总: 扫描行数={stats.scanned_rows}, 待补 image 数={stats.pending_images}, "
        f"成功补传={stats.success_count}, 过期跳过={stats.expired_count}, 失败跳过={stats.failed_count}"
    )


if __name__ == "__main__":
    asyncio.run(main())
