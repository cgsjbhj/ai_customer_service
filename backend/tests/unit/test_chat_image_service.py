#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_image_service.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 聊天图片核心下载服务单测 (首次登记 / 复用+1 / 下载失败 / 上传失败 / 缺 md5sum)

from typing import Dict
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.file_record import FileRecord
from app.repositories.file_record_repository import FileRecordRepository
from app.services.chat_image_service import (
    ChatImageMeta,
    _extract_cos_key,
    download_and_upload,
    register_file_record,
    resolve_image_meta,
)


class TestDownloadAndUpload:
    """download_and_upload (事务外网络 IO) 分支覆盖"""

    async def test_1_download_and_upload_returns_meta(self) -> None:
        """分支①: 下载 + 上传成功 → 返回 ChatImageMeta (file_key 从 access_url 提取)"""
        access_url = (
            "https://bucket-1250000000.cos.ap-guangzhou.myqcloud.com/"
            "ai-customer-service/chat-image/2026-08-03/abc123-msgid1.jpg"
        )
        sdk = MagicMock()
        sdk.get_media_data = MagicMock(return_value=b"fake-image-bytes")
        uploader = MagicMock()
        uploader.upload_bytes = AsyncMock(return_value=MagicMock(access_url=access_url, file_name="msgid1.jpg"))
        msg = {
            "msgid": "msgid1",
            "from_user": "user1",
            "sdkfileid": "sdkfileid-1",
            "md5sum": "abc123",
            "filesize": 2048,
            "msgtype": "image",
        }

        with patch("app.services.chat_image_service.get_cos_uploader", return_value=uploader):
            meta = await download_and_upload(sdk, msg)

        assert meta is not None
        assert meta.md5sum == "abc123"
        assert meta.filesize_kb == 2
        assert meta.file_name == "msgid1.jpg"
        assert meta.access_url == access_url
        assert meta.file_key == _extract_cos_key(access_url)

    async def test_2_download_failure_returns_none(self) -> None:
        """分支②: SDK 下载抛异常 → 返回 None (不抛出)"""
        sdk = MagicMock()
        sdk.get_media_data = MagicMock(side_effect=RuntimeError("sdkfileid 过期"))
        msg = {
            "msgid": "msgid1",
            "sdkfileid": "sdkfileid-1",
            "md5sum": "abc123",
            "filesize": 1024,
        }

        with patch("app.services.chat_image_service.get_cos_uploader") as mock_get_uploader:
            meta = await download_and_upload(sdk, msg)

        assert meta is None
        mock_get_uploader.assert_not_called()

    async def test_3_upload_failure_returns_none(self) -> None:
        """分支③: COS 上传抛异常 → 返回 None (不抛出)"""
        sdk = MagicMock()
        sdk.get_media_data = MagicMock(return_value=b"bytes")
        uploader = MagicMock()
        uploader.upload_bytes = AsyncMock(side_effect=Exception("COS 上传失败"))
        msg = {
            "msgid": "msgid1",
            "sdkfileid": "sdkfileid-1",
            "md5sum": "abc123",
            "filesize": 1024,
        }

        with patch("app.services.chat_image_service.get_cos_uploader", return_value=uploader):
            meta = await download_and_upload(sdk, msg)

        assert meta is None

    async def test_4_missing_md5sum_skips_download(self) -> None:
        """分支④: 缺 md5sum → 返回 None, get_media_data 不被调用"""
        sdk = MagicMock()
        sdk.get_media_data = MagicMock()
        msg = {
            "msgid": "msgid1",
            "sdkfileid": "sdkfileid-1",
            # 缺 md5sum
        }

        with patch("app.services.chat_image_service.get_cos_uploader"):
            meta = await download_and_upload(sdk, msg)

        assert meta is None
        sdk.get_media_data.assert_not_called()

    async def test_5_missing_sdkfileid_or_msgid_skips_download(self) -> None:
        """分支⑤: 缺 sdkfileid 或 msgid → 返回 None, get_media_data 不被调用"""
        sdk = MagicMock()
        sdk.get_media_data = MagicMock()
        msg = {
            "md5sum": "abc123",
            "filesize": 1024,
        }

        with patch("app.services.chat_image_service.get_cos_uploader"):
            meta = await download_and_upload(sdk, msg)

        assert meta is None
        sdk.get_media_data.assert_not_called()

    async def test_6_malformed_access_url_returns_none(self) -> None:
        """#3 韧性: access_url 不含 myqcloud.com → _extract_cos_key 抛 IndexError → 降级 None (不抛出)"""
        sdk = MagicMock()
        sdk.get_media_data = MagicMock(return_value=b"bytes")
        uploader = MagicMock()
        # 无 myqcloud.com, _extract_cos_key 的 split(...)[1] 取不到 → IndexError
        uploader.upload_bytes = AsyncMock(
            return_value=MagicMock(access_url="https://evil.cdn.com/x", file_name="m.jpg")
        )
        msg = {"msgid": "m1", "sdkfileid": "sid", "md5sum": "abc", "filesize": 1024}

        with patch("app.services.chat_image_service.get_cos_uploader", return_value=uploader):
            meta = await download_and_upload(sdk, msg)

        assert meta is None


class TestRegisterFileRecord:
    """register_file_record (事务内 DB 登记/复用) 分支覆盖"""

    async def test_1_first_register_inserts_record(self) -> None:
        """分支①: md5 未命中 → insert 新 file_record (ref_count=1, upload_source=2, chat-image, upload_status=3)"""
        access_url = (
            "https://bucket-1250000000.cos.ap-guangzhou.myqcloud.com/"
            "ai-customer-service/chat-image/2026-08-03/abc123-msgid1.jpg"
        )
        meta = ChatImageMeta(
            md5sum="abc123",
            filesize_kb=2,
            file_name="msgid1.jpg",
            access_url=access_url,
            file_key=_extract_cos_key(access_url),
        )
        msg = {
            "msgid": "msgid1",
            "from_user": "user1",
        }

        repo = MagicMock(spec=FileRecordRepository)
        repo.find_by_md5 = AsyncMock(return_value=None)
        record = MagicMock()
        record.id = 100
        repo.insert = AsyncMock(return_value=record)

        with patch("app.services.chat_image_service.FileRecordRepository", return_value=repo):
            result = await register_file_record(MagicMock(), meta, msg)

        repo.find_by_md5.assert_awaited_once_with("abc123")
        repo.insert.assert_awaited_once_with(
            uploader="user1",
            file_name="msgid1.jpg",
            file_size_kb=2,
            file_md5="abc123",
            ref_count=1,
            file_key=_extract_cos_key(access_url),
            download_url=access_url,
            upload_source=2,
            upload_status=3,
            file_type="jpg",
            business_module="chat-image",
        )
        assert result == {"file_record_id": 100, "image_url": access_url}

    async def test_2_reuse_increments_ref(self) -> None:
        """分支②: md5 命中 → increment_ref(+1), 不复用 insert, 返回既有 download_url"""
        existing = MagicMock()
        existing.id = 5
        existing.download_url = "https://x.myqcloud.com/k"
        repo = MagicMock(spec=FileRecordRepository)
        repo.find_by_md5 = AsyncMock(return_value=existing)
        repo.increment_ref = AsyncMock()
        repo.insert = AsyncMock()

        meta = ChatImageMeta(
            md5sum="abc123",
            filesize_kb=2,
            file_name="msgid1.jpg",
            access_url="https://x.myqcloud.com/k",
            file_key="k",
        )
        msg = {"from_user": "user1"}

        with patch("app.services.chat_image_service.FileRecordRepository", return_value=repo):
            result = await register_file_record(MagicMock(), meta, msg)

        repo.find_by_md5.assert_awaited_once_with("abc123")
        repo.increment_ref.assert_awaited_once_with(5, 1)
        repo.insert.assert_not_awaited()
        assert result == {"file_record_id": 5, "image_url": "https://x.myqcloud.com/k"}


class TestChatImageMetaFromRecord:
    """ChatImageMeta.from_record (跨批/批内去重命中, 复用既有记录) 覆盖"""

    def test_from_record_builds_meta_from_record_fields(self) -> None:
        """from_record 从 FileRecord 字段构造复用 meta (不下载不上传)"""
        record = MagicMock()
        record.file_md5 = "md5x"
        record.file_size_kb = 7
        record.file_name = "keep.jpg"
        record.download_url = "https://b.cos.r.myqcloud.com/k"
        record.file_key = "k"

        meta = ChatImageMeta.from_record(record)

        assert meta.md5sum == "md5x"
        assert meta.filesize_kb == 7
        assert meta.file_name == "keep.jpg"
        assert meta.access_url == "https://b.cos.r.myqcloud.com/k"
        assert meta.file_key == "k"


class TestResolveImageMeta:
    """resolve_image_meta (跨批 DB 预检 + 批内缓存两级去重编排) 分支覆盖"""

    async def test_1_cross_batch_reuse_from_db(self) -> None:
        """分支①: md5 命中 existing_by_md5 (DB 预检) → from_record 复用, 不下载不上传"""
        sdk = MagicMock()
        record = MagicMock()
        record.file_md5 = "dup"
        record.file_size_kb = 3
        record.file_name = "old.jpg"
        record.download_url = "https://b.cos.r.myqcloud.com/old"
        record.file_key = "old"
        existing_by_md5: Dict[str, FileRecord] = {"dup": record}
        uploaded_by_md5: Dict[str, ChatImageMeta] = {}
        msg = {"msgid": "m2", "md5sum": "dup", "sdkfileid": "sid"}

        with patch("app.services.chat_image_service.download_and_upload", new=AsyncMock()) as mock_dl:
            meta = await resolve_image_meta(sdk, msg, existing_by_md5, uploaded_by_md5)

        mock_dl.assert_not_awaited()
        assert meta is not None
        assert meta.md5sum == "dup"
        assert meta.file_key == "old"
        assert meta.access_url == "https://b.cos.r.myqcloud.com/old"
        # 跨批复用不污染批内缓存
        assert "dup" not in uploaded_by_md5

    async def test_2_intra_batch_reuse_cached(self) -> None:
        """分支②: md5 命中 uploaded_by_md5 (本批已上传) → 直接复用, 不再下载"""
        sdk = MagicMock()
        cached_meta = ChatImageMeta(
            md5sum="dup",
            filesize_kb=2,
            file_name="m1.jpg",
            access_url="https://b.cos.r.myqcloud.com/k1",
            file_key="k1",
        )
        existing_by_md5: Dict[str, FileRecord] = {}
        uploaded_by_md5: Dict[str, ChatImageMeta] = {"dup": cached_meta}
        msg = {"msgid": "m2", "md5sum": "dup", "sdkfileid": "sid"}

        with patch("app.services.chat_image_service.download_and_upload", new=AsyncMock()) as mock_dl:
            meta = await resolve_image_meta(sdk, msg, existing_by_md5, uploaded_by_md5)

        mock_dl.assert_not_awaited()
        assert meta is cached_meta

    async def test_3_new_image_downloads_and_caches(self) -> None:
        """分支③: md5 既不在 existing 也不在 uploaded → download_and_upload, 成功写入 uploaded"""
        sdk = MagicMock()
        new_meta = ChatImageMeta(
            md5sum="fresh",
            filesize_kb=4,
            file_name="m1.jpg",
            access_url="https://b.cos.r.myqcloud.com/k",
            file_key="k",
        )
        existing_by_md5: Dict[str, FileRecord] = {}
        uploaded_by_md5: Dict[str, ChatImageMeta] = {}
        msg = {"msgid": "m1", "md5sum": "fresh", "sdkfileid": "sid"}

        with patch(
            "app.services.chat_image_service.download_and_upload",
            new=AsyncMock(return_value=new_meta),
        ) as mock_dl:
            meta = await resolve_image_meta(sdk, msg, existing_by_md5, uploaded_by_md5)

        mock_dl.assert_awaited_once_with(sdk, msg)
        assert meta is new_meta
        assert uploaded_by_md5.get("fresh") is new_meta

    async def test_4_missing_md5sum_returns_none(self) -> None:
        """缺 md5sum → 返回 None, 不下载"""
        sdk = MagicMock()
        msg = {"msgid": "m1", "sdkfileid": "sid"}

        with patch("app.services.chat_image_service.download_and_upload", new=AsyncMock()) as mock_dl:
            meta = await resolve_image_meta(sdk, msg, {}, {})

        mock_dl.assert_not_awaited()
        assert meta is None
