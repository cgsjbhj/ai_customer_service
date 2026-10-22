#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_image_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 聊天图片下载→去重→上传COS→登记/复用 file_record 核心服务
#
# 设计偏离说明 (相对 design.md Decision 5 的 sync_chat_image 单函数):
#   原单函数 sync_chat_image 把"下载+COS上传(网络 IO)"与"find_by_md5 去重 + ref_count 增减(DB 事务)"
#   耦合在一个函数里。但采集是批处理 (incremental_chat_sync 每次处理一批 image 消息), 若在 DB 事务持锁期
#   内逐条执行网络 IO, 会拉长事务、占满连接池。因此拆为两阶段两函数:
#     1) download_and_upload  (事务外, 不接收 db): 下载 + 上传 COS, 返回 ChatImageMeta
#     2) register_file_record (事务内, 接收调用方 session, 不在此 commit): 去重登记/复用, 由调用方
#        在 persist 事务统一 commit
#   调用方 (采集 sync_task / backfill 脚本) 负责编排: 先调 resolve_image_meta (事务外, 含 DB 预检
#   跨批去重 + 批内去重, 命中复用不下载不上传, 杜绝孤儿 COS 对象; 未命中才 download_and_upload),
#   再在 persist 事务内调 register_file_record + 回填 messages_json。

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository
from utils.cos_uploader import get_cos_uploader
from utils.logger_setup import logger

if TYPE_CHECKING:
    from scheduler.chat_sync.sdk_wrapper import SDKManager


@dataclass
class ChatImageMeta:
    """
    聊天图片下载/上传后的元数据 (供事务内登记 file_record 使用)

    :ivar md5sum: 企微下发的图片文件级 MD5 (去重键)
    :ivar filesize_kb: 文件大小 (整数, 单位 KB, 最小为 1)
    :ivar file_name: COS 对象文件名 (格式 {msgid}.jpg)
    :ivar access_url: COS 访问地址
    :ivar file_key: COS 对象 Key (从 access_url 提取)
    """

    md5sum: str
    filesize_kb: int
    file_name: str
    access_url: str
    file_key: str

    @classmethod
    def from_record(cls, record: FileRecord) -> "ChatImageMeta":
        """
        从既有 file_record 构造复用元数据 (跨批/批内去重命中时, 跳过下载上传直接复用)

        :param record: 既有的活跃 file_record
        :type record: FileRecord
        :return: 复用元数据 (file_key/access_url 取自既有记录, 不产生孤儿 COS 对象)
        :rtype: ChatImageMeta
        """
        return cls(
            md5sum=record.file_md5,
            filesize_kb=record.file_size_kb,
            file_name=record.file_name,
            access_url=record.download_url,
            file_key=record.file_key,
        )


async def download_and_upload(sdk: "SDKManager", msg: Dict[str, Any]) -> Optional[ChatImageMeta]:
    """
    事务外阶段一: 按 sdkfileid 下载图片二进制 → 上传 COS, 返回元数据

    下载 (SDKManager.get_media_data, 同步 C-SDK 调用) 与上传 (upload_bytes) 均为网络 IO,
    本函数不接收 db, 必须在 DB 事务之外执行, 避免拉长事务。sdkfileid 过期 / 下载失败 /
    上传失败 / access_url 解析异常均记录异常日志并返回 None (不抛出, 不中断采集批次)。
    去重由调用方 resolve_image_meta 负责 (DB 预检 + 批内缓存), 本函数仅在确属新图时被调用。

    :param sdk: 已初始化的企微 C-SDK 管理器
    :type sdk: SDKManager
    :param msg: 格式化后的消息字典 (含 sdkfileid/md5sum/filesize/msgid, 由 MessageDecryptor._format 写入)
    :type msg: Dict[str, Any]
    :return: 上传成功返回 ChatImageMeta, 缺关键字段或失败返回 None
    :rtype: Optional[ChatImageMeta]
    """
    sdkfileid: Optional[str] = msg.get("sdkfileid")
    md5sum: Optional[str] = msg.get("md5sum")
    filesize: int = msg.get("filesize") or 0
    msgid: Optional[str] = msg.get("msgid")

    if not sdkfileid or not md5sum or not msgid:
        return None

    try:
        data: Optional[bytes] = await asyncio.to_thread(sdk.get_media_data, sdkfileid)
        if data is None:
            logger.warning(f"图片过大无法下载,跳过 msgid={msgid} filesize={filesize}")
            return None
        result = await get_cos_uploader().upload_bytes(
            data=data,
            module_name="chat-image",
            file_name=f"{msgid}.jpg",
            file_md5=md5sum,
            content_type="image/jpeg",
        )
        return ChatImageMeta(
            md5sum=md5sum,
            filesize_kb=max(1, filesize // 1024),
            file_name=f"{msgid}.jpg",
            access_url=result.access_url,
            file_key=_extract_cos_key(result.access_url),
        )
    except Exception:
        logger.exception(f"下载/上传聊天图片失败 msgid={msgid} filesize={filesize}")
        return None


async def resolve_image_meta(
    sdk: "SDKManager",
    msg: Dict[str, Any],
    existing_by_md5: Dict[str, FileRecord],
    uploaded_by_md5: Dict[str, ChatImageMeta],
) -> Optional[ChatImageMeta]:
    """
    去重编排: 决定一条 image 消息是复用 (不下载不上传) 还是新下载上传

    三分支, 杜绝孤儿 COS 对象 (重复图不再各自上传):
    1) 跨批去重 — md5 命中 DB 既有 file_record (existing_by_md5) → from_record 复用;
    2) 批内去重 — md5 命中本批已上传 meta (uploaded_by_md5) → 直接复用;
    3) 新图 — 调 download_and_upload 下载上传, 成功则写入 uploaded_by_md5 供后续同 md5 复用。

    :param sdk: 已初始化的企微 C-SDK 管理器
    :type sdk: SDKManager
    :param msg: 格式化后的消息字典 (取 md5sum)
    :type msg: Dict[str, Any]
    :param existing_by_md5: 调用方预检得到的 md5 → 既有 file_record 映射 (只读)
    :type existing_by_md5: Dict[str, FileRecord]
    :param uploaded_by_md5: 本批已上传的 md5 → meta 映射 (本函数命中新图时追加写入)
    :type uploaded_by_md5: Dict[str, ChatImageMeta]
    :return: 复用或新上传的元数据; 缺 md5sum 或下载上传失败返回 None
    :rtype: Optional[ChatImageMeta]
    """
    md5sum: Optional[str] = msg.get("md5sum")
    if not md5sum:
        return None

    # 跨批去重: DB 已有同 md5 → 复用既有 COS 对象, 不下载不上传
    existing: Optional[FileRecord] = existing_by_md5.get(md5sum)
    if existing is not None:
        return ChatImageMeta.from_record(existing)

    # 批内去重: 本批已上传过同 md5 → 复用, 避免重复上传产生孤儿
    cached: Optional[ChatImageMeta] = uploaded_by_md5.get(md5sum)
    if cached is not None:
        return cached

    # 新图: 下载 + 上传 (事务外网络 IO), 成功则缓存供后续同 md5 复用
    meta: Optional[ChatImageMeta] = await download_and_upload(sdk, msg)
    if meta is not None:
        uploaded_by_md5[md5sum] = meta
    return meta


async def register_file_record(db: AsyncSession, meta: ChatImageMeta, msg: Dict[str, Any]) -> Dict[str, Any]:
    """
    事务内阶段二: 按 md5sum 去重登记/复用 file_record

    命中既有记录 (同 md5sum): ref_count +1, 复用其 COS 对象与 download_url。
    未命中: 新建 file_record (ref_count=1, upload_source=2, business_module="chat-image",
    upload_status=3)。本函数不 commit, 由调用方在 persist 事务内统一 commit, 保证 ref_count 增减
    与 messages_json 回填同事务。

    :param db: 数据库 session (调用方事务内)
    :type db: AsyncSession
    :param meta: 阶段一返回的下载/上传元数据
    :type meta: ChatImageMeta
    :param msg: 格式化后的消息字典 (取 from_user 作为 uploader)
    :type msg: Dict[str, Any]
    :return: 登记结果 {"file_record_id": int, "image_url": str}
    :rtype: Dict[str, Any]
    """
    repo = FileRecordRepository(db)

    existing = await repo.find_by_md5(meta.md5sum)
    if existing is not None:
        await repo.increment_ref(existing.id, 1)
        return {"file_record_id": existing.id, "image_url": existing.download_url}

    record = await repo.insert(
        uploader=msg.get("from_user", ""),
        file_name=meta.file_name,
        file_size_kb=meta.filesize_kb,
        file_md5=meta.md5sum,
        ref_count=1,
        file_key=meta.file_key,
        download_url=meta.access_url,
        upload_source=2,
        upload_status=3,
        file_type="jpg",
        business_module="chat-image",
    )
    return {"file_record_id": record.id, "image_url": meta.access_url}


def _extract_cos_key(access_url: str) -> str:
    """
    从 COS 访问地址提取对象 Key

    访问地址格式固定为 https://{bucket}.cos.{region}.myqcloud.com/{key},
    取 myqcloud.com/ 之后的整段即对象 Key。service 层不依赖 endpoint 层, 故在此
    重新定义一份同名实现 (与 app/api/endpoints/knowledge.py 保持一致)。

    :param access_url: COS 访问地址
    :type access_url: str
    :return: COS 对象 Key
    :rtype: str
    """
    return access_url.split("myqcloud.com/", 1)[1]
