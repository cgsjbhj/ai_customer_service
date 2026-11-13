#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: reply_timeout_state.py
# @Author: 万思磊
# @Date: 2026/10/27
# @Desc: 超时提醒回合状态机 — 封装 reply_timeout_turn/scan 双 Lua 脚本：
#        客户侧消息幂等开回合、有效回复原子闭合、超时回合原子取出并标记已提醒。

from dataclasses import dataclass, field
from typing import List, Optional

from app.core.redis import RedisClient, get_redis_client

# 回合 HASH TTL: 覆盖阈值上限(3600s)的 6 倍, 进程崩溃后回合不残留永久键
TURN_TTL_SECONDS = 21600
# 关闭墓碑 TTL: 同一事件重投窗口内防止已闭合回合被同首条消息重开
DONE_TTL_SECONDS = 600
# 单轮扫描上限: 防极端积压单轮过载(下一轮继续)
SCAN_LIMIT = 200

_TURN_KEY_PREFIX = "rt:turn:"
_OPEN_KEY = "rt:open"
_FIELD_SEP = "\x1f"
_TURN_LUA = "reply_timeout_turn"
_SCAN_LUA = "reply_timeout_scan"
_SCAN_V2_LUA = "reply_timeout_scan_v2"

# 非文本消息的规范化占位摘要（采集侧 content 规范化标签, spec: timeout-message-context）
_PLACEHOLDER_EXCERPT_LABELS = frozenset(
    {
        "【图片】",
        "【语音】",
        "【视频】",
        "【文件】",
        "【位置】",
        "【链接】",
        "【表情】",
        "【名片】",
        "【小程序】",
        "【合并消息】",
        "【红包】",
    }
)


def is_placeholder_excerpt(content: str, msgtype: Optional[str]) -> bool:
    """
    判定消息摘要是否为非文本占位（空内容 / 规范化占位标签 / msgtype 兜底形态）。

    :param content: 消息文本内容（原始, 未 strip 亦可）
    :type content: str
    :param msgtype: 消息类型（image/voice/..., 可空）
    :type msgtype: Optional[str]
    :return: True=占位摘要（可被回合内首条文本补位）
    :rtype: bool
    """
    text = (content or "").strip()
    if not text:
        return True
    if text in _PLACEHOLDER_EXCERPT_LABELS:
        return True
    mt = str(msgtype or "").strip()
    if not mt:
        return False
    return text in (f"【{mt}】", f"[{mt}]")


@dataclass
class TimedOutTurn:
    """
    一条超时未提醒回合。

    :ivar roomid: 群 ID
    :ivar first_at: 首条客户消息毫秒时间戳
    :ivar excerpt: 问题摘要
    :ivar room_name: 群名
    :ivar reminded_wx: 已提醒的 wx 列表（v2 按人语义, 可为空）
    """

    roomid: str
    first_at: int
    excerpt: str
    room_name: str
    reminded_wx: List[str] = field(default_factory=list)


def _sanitize(text: str) -> str:
    """剔除字段分隔符与换行, 防回合字段被载荷内容破坏打包协议。

    :param text: 原始文本
    :type text: str
    :return: 清洗后文本
    :rtype: str
    """
    return text.replace(_FIELD_SEP, " ").replace("\n", " ").replace("\r", " ")


class ReplyTimeoutState:
    """回合状态机门面：全部多命令操作经 Lua 原子执行（项目 Redis 红线）。"""

    async def on_customer_message(
        self,
        roomid: str,
        turn_id: str,
        first_at: int,
        excerpt: str,
        room_name: str,
        is_placeholder: bool = False,
    ) -> bool:
        """
        客户侧消息到达：无开放回合则开启新回合（幂等：墓碑/已开放均跳过）；
        回合已开且既有摘要为占位时，本条文本消息原子补位摘要（spec: timeout-message-context）。

        :param roomid: 群 ID
        :type roomid: str
        :param turn_id: 首条客户消息 msgid（幂等去重键）
        :type turn_id: str
        :param first_at: 消息毫秒时间戳
        :type first_at: int
        :param excerpt: 问题摘要
        :type excerpt: str
        :param room_name: 群名
        :type room_name: str
        :param is_placeholder: 本条摘要是否为非文本占位（占位→文本单向补位判定用）
        :type is_placeholder: bool
        :return: 是否开新回合（False=归入既有回合或墓碑命中）
        :rtype: bool
        """
        client: RedisClient = await get_redis_client()
        result = await client.execute_lua_script(
            _TURN_LUA,
            _TURN_KEY_PREFIX + roomid,
            "customer",
            roomid,
            turn_id,
            first_at,
            _sanitize(excerpt)[:60],
            _sanitize(room_name)[:80],
            TURN_TTL_SECONDS,
            DONE_TTL_SECONDS,
            "1" if is_placeholder else "0",
        )
        if result is False:
            raise RuntimeError("reply_timeout_turn.lua 执行失败(fail-loud, 禁止降级)")
        return result == 1

    async def on_valid_reply(self, roomid: str) -> bool:
        """
        有效回复到达：原子闭合当前回合（删回合 + 摘索引 + 写墓碑）。

        :param roomid: 群 ID
        :type roomid: str
        :return: 是否闭合了回合（False=本无开放回合, 幂等）
        :rtype: bool
        """
        client: RedisClient = await get_redis_client()
        result = await client.execute_lua_script(
            _TURN_LUA,
            _TURN_KEY_PREFIX + roomid,
            "close",
            roomid,
            "",
            0,
            "",
            "",
            TURN_TTL_SECONDS,
            DONE_TTL_SECONDS,
        )
        if result is False:
            raise RuntimeError("reply_timeout_turn.lua 执行失败(fail-loud, 禁止降级)")
        return result == 1

    async def scan_timed_out(self, now_ms: int, threshold_seconds: int) -> List[TimedOutTurn]:
        """
        原子扫描超时未提醒回合：取出即置 reminded=1（同回合只提醒一次）。

        :param now_ms: 当前毫秒时间戳
        :type now_ms: int
        :param threshold_seconds: 超时阈值秒
        :type threshold_seconds: int
        :return: 超时回合列表（已原子标记, 不会重复返回）
        :rtype: List[TimedOutTurn]
        """
        client: RedisClient = await get_redis_client()
        result = await client.execute_lua_script(
            _SCAN_LUA,
            _OPEN_KEY,
            now_ms,
            threshold_seconds * 1000,
            _TURN_KEY_PREFIX,
            SCAN_LIMIT,
        )
        if result is False:
            raise RuntimeError("reply_timeout_scan.lua 执行失败(fail-loud, 禁止降级)")
        turns: List[TimedOutTurn] = []
        for packed in result or []:
            parts: List[str] = str(packed).split(_FIELD_SEP)
            if len(parts) < 4:
                continue
            turns.append(
                TimedOutTurn(
                    roomid=parts[0],
                    first_at=int(parts[1] or 0),
                    excerpt=parts[2],
                    room_name=parts[3],
                )
            )
        return turns


async def get_open_turn_roomids() -> List[str]:
    """
    调试/测试辅助：当前开放回合的群 ID 列表（非原子路径, 不用于业务判定）。

    :return: 开放回合 roomid 列表
    :rtype: List[str]
    """
    client: RedisClient = await get_redis_client()
    conn = await client.get_conn()
    members = await conn.zrange(_OPEN_KEY, 0, -1)
    return [m.decode("utf-8") if isinstance(m, bytes) else str(m) for m in members]


async def read_turn(roomid: str) -> Optional[dict]:
    """
    调试/测试辅助：读取回合 HASH 全字段（非业务路径）。

    :param roomid: 群 ID
    :type roomid: str
    :return: 字段字典, 无回合返回 None
    :rtype: Optional[dict]
    """
    client: RedisClient = await get_redis_client()
    conn = await client.get_conn()
    data = await conn.hgetall(_TURN_KEY_PREFIX + roomid)
    if not data:
        return None
    return {
        (k.decode("utf-8") if isinstance(k, bytes) else k): (v.decode("utf-8") if isinstance(v, bytes) else v)
        for k, v in data.items()
    }


class ReplyTimeoutStateV2(ReplyTimeoutState):
    """按人提醒语义的状态机扩展（spec: reply-timeout-rules）：扫描返回未"全员完"回合及其已提醒人列表。"""

    async def scan_timed_out_v2(self, now_ms: int, min_threshold_ms: int) -> List[TimedOutTurn]:
        """
        原子扫描超时回合（v2）：跳过 rall 全员已提醒完的，返回回合字段 + 已提醒 wx 列表。

        :param now_ms: 当前毫秒时间戳
        :type now_ms: int
        :param min_threshold_ms: 全体最小档毫秒
        :type min_threshold_ms: int
        :return: 超时回合列表（含已提醒人, Python 按人判档）
        :rtype: List[TimedOutTurn]
        """
        client: RedisClient = await get_redis_client()
        result = await client.execute_lua_script(
            _SCAN_V2_LUA,
            _OPEN_KEY,
            now_ms,
            min_threshold_ms,
            _TURN_KEY_PREFIX,
            SCAN_LIMIT,
        )
        if result is False:
            raise RuntimeError("reply_timeout_scan_v2.lua 执行失败(fail-loud, 禁止降级)")
        turns: List[TimedOutTurn] = []
        for packed in result or []:
            parts: List[str] = str(packed).split(_FIELD_SEP)
            if len(parts) < 5:
                continue
            turns.append(
                TimedOutTurn(
                    roomid=parts[0],
                    first_at=int(parts[1] or 0),
                    excerpt=parts[2],
                    room_name=parts[3],
                    reminded_wx=[w for w in parts[4].split(",") if w],
                )
            )
        return turns

    async def mark_person_reminded(self, roomid: str, wx_user_id: str) -> None:
        """
        标记某回合某负责人已提醒（单命令原子 HSET）。

        :param roomid: 群 ID
        :type roomid: str
        :param wx_user_id: 负责人 wx
        :type wx_user_id: str
        :return: None
        :rtype: None
        """
        client: RedisClient = await get_redis_client()
        conn = await client.get_conn()
        await conn.hset(_TURN_KEY_PREFIX + roomid, f"ru:{wx_user_id}", "1")

    async def mark_all_reminded(self, roomid: str) -> None:
        """
        标记回合全员提醒完（扫描不再返回, 等闭合或 TTL）。

        :param roomid: 群 ID
        :type roomid: str
        :return: None
        :rtype: None
        """
        client: RedisClient = await get_redis_client()
        conn = await client.get_conn()
        await conn.hset(_TURN_KEY_PREFIX + roomid, "rall", "1")
