#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: crypto.py
# @Author: 金松
# @Date: 2026/7/13
# @Desc: RSA PKCS1 解密企微 encrypt_random_key，将 Base64 编码的密钥解密为明文 encrypt_key
#        用于后续调用 C-SDK DecryptData 解密消息正文

import base64
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from utils.logger_setup import logger


class RSADecryptor:
    """
    RSA PKCS1 解密器
    加载 2048-bit RSA 私钥 (PEM 格式)，对企微 encrypt_random_key 进行 Base64 解码后解密
    """

    def __init__(self, private_key_path: str) -> None:
        """
        :param private_key_path: PEM 格式 RSA 私钥文件路径
        """
        self._private_key_path = private_key_path
        self._private_key: Optional[rsa.RSAPrivateKey] = None

    # ── 公开属性 ────────────────────────────────────

    @property
    def is_loaded(self) -> bool:
        """
        私钥是否已成功加载
        :return: True 表示可执行解密
        :rtype: bool
        """
        return self._private_key is not None

    # ── 私钥加载 ─────────────────────────────────────

    def load_private_key(self) -> None:
        """
        从 PEM 文件读取 RSA 私钥
        若文件不存在或格式错误，抛出 FileNotFoundError / ValueError

        :raises FileNotFoundError: 私钥文件不存在
        :raises ValueError: 私钥格式错误或非 RSA 私钥
        :return: None
        :rtype: None
        """
        key_path = Path(self._private_key_path)

        if not key_path.exists():
            error_msg = f"RSA 私钥文件不存在: {self._private_key_path}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        try:
            with key_path.open("rb") as f:
                key = serialization.load_pem_private_key(f.read(), password=None)
        except ValueError as exc:
            error_msg = f"RSA 私钥格式解析失败: {exc}"
            logger.error(error_msg)
            raise ValueError(error_msg) from exc

        if not isinstance(key, rsa.RSAPrivateKey):
            error_msg = "加载的密钥不是 RSA 私钥"
            logger.error(error_msg)
            raise ValueError(error_msg)

        self._private_key = key
        logger.info("RSA 私钥加载成功: %s", self._private_key_path)

    # ── 解密 ─────────────────────────────────────────

    def decrypt(self, encrypt_random_key_b64: str) -> str:
        """
        解密 encrypt_random_key

        流程:
        1. Base64 decode 传入的 encrypt_random_key
        2. RSA PKCS1v15 解密得到原始字节
        3. 解码为 UTF-8 字符串 (即 encrypt_key)

        :param encrypt_random_key_b64: 从 chatdata 中获取的 Base64 编码的加密密钥
        :type encrypt_random_key_b64: str
        :return: 解密后的 encrypt_key (UTF-8 字符串)
        :rtype: str
        :raises RuntimeError: 私钥未加载时抛出
        :raises ValueError: Base64 解码或 RSA 解密失败时抛出
        """
        if self._private_key is None:
            raise RuntimeError("RSA 私钥未加载，请先调用 load_private_key()")

        try:
            encrypted_bytes = base64.b64decode(encrypt_random_key_b64)
        except Exception as exc:
            raise ValueError(f"Base64 解码 encrypt_random_key 失败: {exc}") from exc

        try:
            decrypted_bytes = self._private_key.decrypt(
                encrypted_bytes,
                padding.PKCS1v15(),
            )
        except Exception as exc:
            raise ValueError(f"RSA 解密失败: {exc}") from exc

        return decrypted_bytes.decode("utf-8")
