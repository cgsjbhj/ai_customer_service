#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: constants.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 全局不可变常量与业务错误码 (所有环境共享)

from enum import IntEnum


class ErrorCode(IntEnum):
    """
    业务错误码, 用于统一响应体的 code 字段
    成功为 0, 错误为非 0 的 1xxx 业务码; HTTP status 仍由 JSONResponse.status_code 承载标准码
    """

    SUCCESS = 0
    # 1xxx: 通用错误
    INTERNAL_ERROR = 1000
    INVALID_REQUEST = 1001
    UNAUTHORIZED = 1002
    FORBIDDEN = 1003
    NOT_FOUND = 1004
    # 2xxx: 认证与账号
    INVALID_CREDENTIALS = 2001  # 用户名或密码错误
    ACCOUNT_DISABLED = 2002  # 账号已禁用
    USERNAME_ALREADY_EXISTS = 2003  # 用户名已存在
    OLD_PASSWORD_INCORRECT = 2004  # 旧密码错误
    PASSWORD_MISMATCH = 2005  # 两次密码不一致
    # 3xxx: 注册码
    REGISTRATION_CODE_INVALID = 3001  # 注册码无效
    REGISTRATION_CODE_USED = 3002  # 注册码已被使用
    # 4xxx: 角色
    ADMIN_ROLE_EXISTS = 4001  # 管理员角色已存在
    ADMIN_ROLE_NOT_DELETABLE = 4002  # 管理员角色不可删除


# 分页默认值
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


# Excel 导出字符串清洗 — XML 1.0 仅允许 \t(0x09) \n(0x0A) \r(0x0D) 三个控制字符，
# 其余控制字符（如 \x0b 垂直制表符）会让 openpyxl 写 xlsx 时抛 IllegalCharacterError。
# 模块加载时用 str.maketrans 建一次删除表，openpyxl 写入前经 str.translate 剔除这些非法码点。
DELETE_ILLEGAL_XML_CHARS = str.maketrans({code: None for code in range(0x20) if code not in (0x09, 0x0A, 0x0D)})
