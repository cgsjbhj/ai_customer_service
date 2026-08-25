#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: logger_setup.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: 基于 loguru 的日志模块 — 独立于 FastAPI 服务, 可被消费者/定时任务直接引入
#
# 设计说明:
#   - 使用 logger.patch() 在每条记录进入 handler 前注入自定义 JSON 字符串到 extra.json_line
#   - handler 的 format 直接引用 {extra[json_line]}, 避免 callable format 被二次处理

import json
import os
import socket
import sys
from contextvars import ContextVar
from pathlib import Path

from loguru import logger

# ── Request-ID 上下文变量 ────────────────────────────────────────────────
_request_id_var: ContextVar[str] = ContextVar("request_id", default="")


def set_request_id(request_id: str = "") -> None:
    """
    设置当前上下文的请求 ID
    :param request_id: 请求 ID, 空字符串表示清除
    :type request_id: str
    """
    _request_id_var.set(request_id)


def get_request_id() -> str:
    """
    获取当前上下文的请求 ID
    :return: 请求 ID
    :rtype: str
    """
    return _request_id_var.get()


# ── Request-URI 上下文变量 ───────────────────────────────────────────────
_request_uri_var: ContextVar[str] = ContextVar("request_uri", default="")


def set_request_uri(uri: str = "") -> None:
    """
    设置当前上下文的请求 URI
    :param uri: 请求路径, 空字符串表示清除
    :type uri: str
    """
    _request_uri_var.set(uri)


def get_request_uri() -> str:
    """
    获取当前上下文的请求 URI
    :return: 请求路径
    :rtype: str
    """
    return _request_uri_var.get()


# ── 本机内网 IP（模块加载时缓存一次） ──────────────────────────────────


def _get_local_ip() -> str:
    """
    获取本机内网 IP 地址 (通过 UDP 套接字探测)
    :return: IP 字符串, 失败时返回 127.0.0.1
    :rtype: str
    """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        # 不需要真正建立连接, connect 仅用于获取路由选定的本地地址
        s.connect(("8.8.8.8", 80))
        ip: str = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


LOCAL_IP = _get_local_ip()

# ── 配置: DEBUG 环境变量判定 ─────────────────────────────────────────────
DEBUG = os.getenv("DEBUG", "").lower() in ("true", "1", "yes")

# ── 服务名: 决定日志子目录, 三个进程(api/consumer/scheduler)在各自 Deployment 注入 ──
SERVICE_NAME = os.getenv("SERVICE_NAME", "api")

# ── 日志目录 ─────────────────────────────────────────────────────────────
if sys.platform.startswith("linux"):
    _log_dir = Path("/data/logs/gm_customer_service") / SERVICE_NAME
else:
    # 非 Linux 平台: 记录到 backend/logs/{SERVICE_NAME}/
    _log_dir = Path(__file__).resolve().parent.parent / "logs" / SERVICE_NAME

_log_dir.mkdir(parents=True, exist_ok=True)

# ── Patch: 在每条记录上附加 JSON 格式的日志行 ──────────────────────────


def _patch_record(record) -> None:
    """
    将日志记录注入为 JSON 字符串, 存储在 record['extra']['json_line']
    输出字段:
        level       - 日志级别 (小写: info/warning/error)
        timestamp   - 毫秒级时间戳
        file_path   - 源文件路径及行号
        local_ip    - 本机内网 IP
        msg         - 日志消息
        request-id  - 请求 ID (通过 contextvars 注入)
        uri         - 请求 URI 路径 (通过 contextvars 注入)
    另将 logger.bind() 附加的已知诊断字段 (queue_name/failure_stage/exception_type 等)
    原样写入 JSON, 便于在消费者异常日志中直接检索异常类型与失败阶段
    :param record: loguru Record 对象 (可变)
    """
    timestamp_ms: int = int(record["time"].timestamp() * 1000)
    extra = record["extra"]

    log_entry = {
        "level": record["level"].name.upper(),
        "timestamp": timestamp_ms,
        "file_path": f"{record['file'].path}:{record['line']}",
        "local_ip": LOCAL_IP,
        "msg": record["message"],
        "request-id": _request_id_var.get() or "",
        "uri": _request_uri_var.get() or "",
    }
    # 输出 logger.bind() 附加的已知诊断字段 (消费者异常分类等), 仅在调用方 bind 时出现
    for field_name in (
        "queue_name",
        "failure_stage",
        "exception_type",
        "raw_message_size",
    ):
        if field_name in extra:
            log_entry[field_name] = extra[field_name]

    record["extra"]["json_line"] = json.dumps(log_entry, ensure_ascii=False)


logger = logger.patch(_patch_record)

# ── 移除默认 Handler 并添加自定义 Handler ──────────────────────────────
logger.remove()

_JSON_FORMAT = "{extra[json_line]}"

if DEBUG:
    # 调试模式: 仅在终端输出, 不持久化
    logger.add(
        sys.stdout,
        format=_JSON_FORMAT,
        level="DEBUG",
    )
else:
    # 非调试模式: 写入文件, 按天轮转, 保留 15 天
    logger.add(
        _log_dir / "gm_customer_service_{time:YYYY-MM-DD}.log",
        format=_JSON_FORMAT,
        level="INFO",
        rotation="00:00",
        retention="15 days",
        encoding="utf-8",
    )

__all__ = [
    "logger",
    "set_request_id",
    "get_request_id",
    "set_request_uri",
    "get_request_uri",
]
