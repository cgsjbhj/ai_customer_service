#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_cos_uploader.py
# @Author: 金松
# @Date: 2026/7/30
# @Desc: COSFileUploader 单元测试

from unittest.mock import MagicMock, patch

import pytest
from qcloud_cos import CosClientError, CosServiceError

from utils.cos_uploader import _MODULE_NAME_RE, COSFileUploader, CosUploadResult

# 测试用固定 file_md5 (内容寻址前缀)
_MD5 = "abc123def456"


class TestModuleNameValidation:
    """module_name 校验规则"""

    def test_valid_names(self):
        cases = ["reports", "avatars", "my_module", "mod-123", "Abc_123-X"]
        for name in cases:
            assert _MODULE_NAME_RE.match(name), f"{name!r} should be valid"

    def test_rejects_dot_dot(self):
        with pytest.raises(ValueError, match="不能包含 '..'"):
            COSFileUploader._validate_module_name("../etc")

    def test_rejects_slash_prefix(self):
        with pytest.raises(ValueError, match="不能以 '/' 开头或结尾"):
            COSFileUploader._validate_module_name("/etc")

    def test_rejects_slash_suffix(self):
        with pytest.raises(ValueError, match="不能以 '/' 开头或结尾"):
            COSFileUploader._validate_module_name("etc/")

    def test_rejects_empty(self):
        with pytest.raises(ValueError, match="module_name 不能为空"):
            COSFileUploader._validate_module_name("")

    def test_rejects_special_chars(self):
        with pytest.raises(ValueError, match="仅允许字母/数字/下划线/连字符"):
            COSFileUploader._validate_module_name("hello world")


class TestKeyAndUrl:
    """Key 和 URL 构造"""

    def test_make_key_format(self):
        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        key = uploader._make_key("reports", "file.xlsx", _MD5)
        assert key.startswith("ai-customer-service/reports/")
        assert key.endswith(f"/{_MD5}-file.xlsx")
        parts = key.split("/")
        date_part = parts[2]
        assert len(date_part) == 10
        assert date_part[4] == "-" and date_part[7] == "-"

    def test_make_key_uses_md5_prefix_to_prevent_collision(self):
        """同名不同 md5 → 不同 key, 防止 COS 对象互相覆盖"""
        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        key_a = uploader._make_key("knowledge", "faq.txt", "md5aaa")
        key_b = uploader._make_key("knowledge", "faq.txt", "md5bbb")
        assert key_a != key_b
        assert key_a.endswith("/md5aaa-faq.txt")
        assert key_b.endswith("/md5bbb-faq.txt")

    def test_make_url(self):
        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        url = uploader._make_url("ai-customer-service/reports/2026-07-30/file.xlsx")
        assert url == "https://test-123.cos.ap-guangzhou.myqcloud.com/ai-customer-service/reports/2026-07-30/file.xlsx"


class TestUploadBytes:
    """upload_bytes 方法"""

    @patch("utils.cos_uploader.CosS3Client")
    async def test_upload_bytes_returns_result(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.upload_bytes(b"hello", "reports", "test.txt", _MD5)

        assert isinstance(result, CosUploadResult)
        assert result.file_name == "test.txt"
        assert result.access_url.startswith(
            "https://test-123.cos.ap-guangzhou.myqcloud.com/ai-customer-service/reports/"
        )
        assert result.access_url.endswith(f"/{_MD5}-test.txt")

    @patch("utils.cos_uploader.CosS3Client")
    async def test_upload_bytes_passes_md5_prefixed_key_to_client(self, mock_client_cls):
        """上传时传给 COS SDK 的 Key 含 {md5}- 前缀"""
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        await uploader.upload_bytes(b"hello", "reports", "test.txt", _MD5)

        key = mock_client.put_object.call_args.kwargs["Key"]
        assert f"/{_MD5}-test.txt" in key

    @patch("utils.cos_uploader.CosS3Client")
    async def test_upload_bytes_with_content_type(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        await uploader.upload_bytes(b"\x89PNG", "avatars", "photo.png", _MD5, content_type="image/png")

        call_kwargs = mock_client.put_object.call_args.kwargs
        assert call_kwargs["ContentType"] == "image/png"

    async def test_upload_bytes_rejects_bad_module_name(self):
        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        with pytest.raises(ValueError, match="不能包含 '..'"):
            await uploader.upload_bytes(b"x", "../bad", "f.txt", _MD5)


class TestUploadFile:
    """upload_file 方法"""

    @patch("utils.cos_uploader.CosS3Client")
    async def test_upload_file_returns_result(self, mock_client_cls, tmp_path):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        test_file = tmp_path / "hello.txt"
        test_file.write_text("hello world")

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.upload_file(str(test_file), "reports", "hello.txt", _MD5)

        assert isinstance(result, CosUploadResult)
        assert result.file_name == "hello.txt"
        assert "ai-customer-service/reports/" in result.access_url
        assert result.access_url.endswith(f"/{_MD5}-hello.txt")

    async def test_upload_file_rejects_bad_module_name(self):
        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        with pytest.raises(ValueError, match="不能以 '/' 开头或结尾"):
            await uploader.upload_file("/tmp/fake.txt", "/bad", "f.txt", _MD5)


class TestGetCosUploader:
    """get_cos_uploader 单例工厂"""

    def test_returns_cos_file_uploader_instance(self):
        from utils.cos_uploader import get_cos_uploader

        uploader = get_cos_uploader()
        assert isinstance(uploader, COSFileUploader)

    def test_same_instance_on_second_call(self):
        from utils.cos_uploader import get_cos_uploader

        a = get_cos_uploader()
        b = get_cos_uploader()
        assert a is b


class TestDownloadBytes:
    """download_bytes 方法"""

    def _make_body(self, chunks: list) -> MagicMock:
        body = MagicMock()
        body.get_stream.return_value = iter(chunks)
        return body

    @patch("utils.cos_uploader.CosS3Client")
    async def test_download_bytes_returns_content(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        body = self._make_body([b"hello ", b"world"])
        mock_client.get_object.return_value = {"Body": body}

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.download_bytes("reports/test.txt")

        assert result == b"hello world"
        mock_client.get_object.assert_called_once_with(Bucket="test-123", Key="reports/test.txt")

    @patch("utils.cos_uploader.CosS3Client")
    async def test_download_bytes_single_chunk(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        body = self._make_body([b"\x89PNG"])
        mock_client.get_object.return_value = {"Body": body}

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.download_bytes("avatars/photo.png")

        assert result == b"\x89PNG"

    @patch("utils.cos_uploader.CosS3Client")
    async def test_download_bytes_raises_on_missing_key(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        not_found = CosServiceError(
            method="GET",
            message="<Error><Code>NoSuchKey</Code><Message>no such key</Message></Error>",
            status_code=404,
        )
        mock_client.get_object.side_effect = not_found

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        with pytest.raises(CosServiceError) as exc_info:
            await uploader.download_bytes("reports/missing.txt")

        assert exc_info.value.get_status_code() == 404


class TestDeleteObject:
    """delete_object 方法"""

    @patch("utils.cos_uploader.CosS3Client")
    async def test_delete_object_calls_client(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.delete_object("reports/test.txt")

        assert result is None
        mock_client.delete_object.assert_called_once_with(Bucket="test-123", Key="reports/test.txt")

    @patch("utils.cos_uploader.CosS3Client")
    async def test_delete_object_404_returns_none(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        not_found = CosServiceError(
            method="DELETE",
            message="<Error><Code>NoSuchKey</Code><Message>no such key</Message></Error>",
            status_code=404,
        )
        mock_client.delete_object.side_effect = not_found

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        result = await uploader.delete_object("reports/missing.txt")
        assert result is None

    @patch("utils.cos_uploader.CosS3Client")
    async def test_delete_object_non_404_cos_error_raises(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        server_error = CosServiceError(
            method="DELETE",
            message="<Error><Code>InternalError</Code></Error>",
            status_code=500,
        )
        mock_client.delete_object.side_effect = server_error

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        with pytest.raises(CosServiceError) as exc_info:
            await uploader.delete_object("reports/test.txt")
        assert exc_info.value.get_status_code() == 500

    @patch("utils.cos_uploader.CosS3Client")
    async def test_delete_object_cos_client_error_raises(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        mock_client.delete_object.side_effect = CosClientError("connection refused")

        uploader = COSFileUploader(secret_id="id", secret_key="key", region="ap-guangzhou", bucket="test-123")
        uploader._client = mock_client

        with pytest.raises(CosClientError):
            await uploader.delete_object("reports/test.txt")
