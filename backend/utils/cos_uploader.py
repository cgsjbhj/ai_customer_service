#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: cos_uploader.py
# @Author: 金松
# @Date: 2026/7/30
# @Desc: 腾讯云 COS 文件上传公用工具 — 封装简单上传, 供 API/消费者/定时任务复用

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from qcloud_cos import CosConfig, CosS3Client, CosServiceError

from app.core.config import settings

# UTC+8 时区
_TZ_CN = timezone(timedelta(hours=8))

# module_name 合法字符: 字母/数字/下划线/连字符
_MODULE_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


@dataclass
class CosUploadResult:
    """COS 上传结果"""

    file_name: str
    access_url: str


class COSFileUploader:
    """腾讯云 COS 文件上传器 — 简单上传 (put_object / put_object_from_local_file)"""

    def __init__(self, secret_id: str, secret_key: str, region: str, bucket: str) -> None:
        """
        初始化 COS 客户端

        :param secret_id: 腾讯云密钥 ID
        :param secret_key: 腾讯云密钥 Key
        :param region: COS 地域
        :param bucket: 存储桶名 (含 APPID)
        :raises ValueError: 任一凭证 (secret_id/secret_key/region/bucket) 为空时抛出
        """
        if not (secret_id and secret_key and region and bucket):
            raise ValueError("COS 凭证 (secret_id/secret_key/region/bucket) 不能为空")
        self._region = region
        self._bucket = bucket

        config = CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key, Scheme="https")
        self._client = CosS3Client(config)

    # ── 公开异步方法 ──────────────────────────────────────

    async def upload_bytes(
        self,
        data: bytes,
        module_name: str,
        file_name: str,
        file_md5: str,
        content_type: str = "application/octet-stream",
    ) -> CosUploadResult:
        """
        上传字节流到 COS

        :param data: 文件内容
        :param module_name: 业务模块名 (仅字母/数字/下划线/连字符)
        :param file_name: 文件名
        :param file_md5: 文件级 MD5 (内容寻址前缀, 与 DB file_records.file_md5 单一来源一致, 防同名不同内容覆盖)
        :param content_type: MIME 类型, 默认 application/octet-stream
        :return: 上传结果 (文件名 + 访问地址)
        :raises ValueError: module_name 非法
        :raises CosClientError | CosServiceError: COS SDK 异常
        """
        self._validate_module_name(module_name)
        key = self._make_key(module_name, file_name, file_md5)

        def _sync() -> None:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )

        await asyncio.to_thread(_sync)
        return CosUploadResult(file_name=file_name, access_url=self._make_url(key))

    async def upload_file(
        self,
        local_path: str,
        module_name: str,
        file_name: str,
        file_md5: str,
        content_type: str = "application/octet-stream",
    ) -> CosUploadResult:
        """
        上传本地文件到 COS

        :param local_path: 本地文件路径
        :param module_name: 业务模块名 (仅字母/数字/下划线/连字符)
        :param file_name: 文件名
        :param file_md5: 文件级 MD5 (内容寻址前缀, 与 DB file_records.file_md5 单一来源一致, 防同名不同内容覆盖)
        :param content_type: MIME 类型, 默认 application/octet-stream
        :return: 上传结果 (文件名 + 访问地址)
        :raises ValueError: module_name 非法
        :raises FileNotFoundError: 本地文件不存在
        :raises CosClientError | CosServiceError: COS SDK 异常
        """
        self._validate_module_name(module_name)
        key = self._make_key(module_name, file_name, file_md5)

        def _sync() -> None:
            self._client.put_object_from_local_file(
                Bucket=self._bucket,
                LocalFilePath=local_path,
                Key=key,
                ContentType=content_type,
            )

        await asyncio.to_thread(_sync)
        return CosUploadResult(file_name=file_name, access_url=self._make_url(key))

    async def download_bytes(self, key: str) -> bytes:
        """
        从 COS 下载对象内容为字节流

        :param key: COS 对象 Key
        :return: 对象内容字节流
        :raises CosClientError | CosServiceError: COS SDK 异常 (对象不存在为 CosServiceError 404)
        """

        def _sync() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            return b"".join(response["Body"].get_stream())

        return await asyncio.to_thread(_sync)

    async def delete_object(self, key: str) -> None:
        """
        从 COS 删除对象 (404 幂等: 对象已不存在视为删除成功)

        :param key: COS 对象 Key
        :raises CosClientError: COS 连接错误
        :raises CosServiceError: COS 服务端错误 (非 404, 如 5xx)
        """
        try:

            def _sync() -> None:
                self._client.delete_object(Bucket=self._bucket, Key=key)

            await asyncio.to_thread(_sync)
        except CosServiceError as e:
            if e.get_status_code() == 404:
                return  # 对象已不存在, 视为删除成功 (幂等)
            raise

    # ── 内部方法 ──────────────────────────────────────────

    @staticmethod
    def _today_cn() -> str:
        """
        返回 UTC+8 当前日期, 格式 YYYY-MM-DD

        :return: 日期字符串
        """
        return datetime.now(_TZ_CN).strftime("%Y-%m-%d")

    @staticmethod
    def _validate_module_name(module_name: str) -> None:
        """
        校验 module_name 仅含合法字符, 不含路径穿越

        :param module_name: 业务模块名
        :raises ValueError: 非法 module_name
        """
        if not module_name:
            raise ValueError("module_name 不能为空")
        if ".." in module_name:
            raise ValueError(f"module_name 不能包含 '..': {module_name!r}")
        if module_name.startswith("/") or module_name.endswith("/"):
            raise ValueError(f"module_name 不能以 '/' 开头或结尾: {module_name!r}")
        if not _MODULE_NAME_RE.match(module_name):
            raise ValueError(f"module_name 仅允许字母/数字/下划线/连字符, 实际值: {module_name!r}")

    def _make_key(self, module_name: str, file_name: str, file_md5: str) -> str:
        """
        构造 COS 对象 Key: ai-customer-service/{module_name}/{date}/{file_md5}-{file_name}

        文件名加 {file_md5}- 前缀做内容寻址: 同名不同内容的文件 md5 不同 → key 不同, 不会互相覆盖。
        file_md5 由调用方传入 (业务层算, 与 DB file_records.file_md5 单一来源一致)。

        :param module_name: 业务模块名
        :param file_name: 文件名
        :param file_md5: 文件级 MD5 (内容寻址前缀)
        :return: COS 对象 Key
        """
        date_str = self._today_cn()
        return f"ai-customer-service/{module_name}/{date_str}/{file_md5}-{file_name}"

    def _make_url(self, key: str) -> str:
        """
        构造 COS 默认域名访问地址

        :param key: COS 对象 Key
        :return: 完整访问 URL
        """
        return f"https://{self._bucket}.cos.{self._region}.myqcloud.com/{key}"


@lru_cache
def get_cos_uploader() -> COSFileUploader:
    """
    获取 COSFileUploader 单例 (进程级, 复用 CosS3Client 连接)

    :return: COSFileUploader 实例
    :raises ValueError: settings 中 COS 凭证缺失时抛出
    """
    return COSFileUploader(
        secret_id=settings.COS_SECRET_ID,
        secret_key=settings.COS_SECRET_KEY,
        region=settings.COS_REGION,
        bucket=settings.COS_BUCKET,
    )
