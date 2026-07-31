#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_analysis_pairing.py
# @Author: Claude
# @Date: 2026/7/31
# @Desc: 「客户问 → 员工答」配对算法（纯函数，不依赖 DB）

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# 回复人类型枚举（与 wecom_external_users.user_type 对齐）
SENDER_TYPE_BOT = 1
SENDER_TYPE_STAFF = 2
SENDER_TYPE_CUSTOMER = 3

# 回复时长分桶（秒）
BUCKETS = ("under_1", "1_5", "5_15", "15_30", "over_30", "unanswered")


@dataclass
class PairingEvent:
    """
    单个「客户问 → 员工答」回合的纯数据视图。

    不耦合 ORM，由 :class:`ReplyPairingService` 产出，报告 service 负责落库时映射为
    :class:`ChatAnalysisReplyEvent`。

    :ivar customer_wx_user_id: 客户企微 userid
    :ivar question_msgid: 客户问题消息 ID
    :ivar question_msgtime: 客户问题消息时间（毫秒）
    :ivar question_content: 客户问题文本
    :ivar reply_msgid: 回复消息 ID（未回复为 None）
    :ivar reply_msgtime: 回复消息时间（毫秒）
    :ivar reply_duration_seconds: 回复时长（秒；未回复为 None）
    :ivar responder_type: 回复人类型 1=机器人/2=员工/None=未回复
    :ivar bucket: 分桶 under_1/1_5/5_15/15_30/over_30/unanswered
    """

    customer_wx_user_id: str
    question_msgid: str
    question_msgtime: int
    question_content: Optional[str]
    reply_msgid: Optional[str]
    reply_msgtime: Optional[int]
    reply_duration_seconds: Optional[int]
    responder_type: Optional[int]
    bucket: str


class ReplyPairingService:
    """「客户问 → 员工答」配对算法，纯函数实现，可独立单测。

    算法说明（按 msgtime 升序扫描单个群的消息流）：

    1. 遇到一条客户消息（sender_type=3）开启一个「回合」，记下问题消息。
    2. 后续向前扫描，**第一条** sender_type∈{1,2}（机器人/员工）的消息视为该回合的回复；
       回复时长 = (回复 msgtime − 客户 msgtime) / 1000 秒。
    3. 客户在等待期间连续发言：仅首条客户消息作为回合起点，后续客户消息不触发新回合
       （由内层扫描跳过 sender_type=3 自然实现）。
    4. 若扫描到群尾仍未出现机器人/员工回复 → 产出一条 ``bucket=unanswered`` 事件，
       且吸收其后所有客户消息（不重复计时）。
    5. 时长分桶边界归下界：60s 归 ``1_5``、300s 归 ``5_15``、900s 归 ``15_30``、1800s 归 ``over_30``。

    设计 reconciliation：spec 中「15 分钟未回复即 unanswered」与「15-30 / >30 分钟仍算回复」
    存在矛盾。本算法采用后者（与 6 个分桶设计一致）：扫描找出第一条回复，按时长归入对应已回复桶；
    unanswered 仅在剩余消息流中完全不存在机器人/员工回复时产出。
    """

    def pair(self, messages: List[Dict[str, Any]]) -> List[PairingEvent]:
        """
        对单个群已规范化的消息流执行配对，产出回合事件列表。

        :param messages: 规范化消息列表，每项需含 msgid/sender_type/msgtime，
                         可选 content/from_user/from_user_name
        :type messages: List[Dict[str, Any]]
        :return: 回合事件列表
        :rtype: List[PairingEvent]
        """
        ordered = sorted(
            messages,
            key=lambda item: (
                int(item.get("msgtime") or 0),
                str(item.get("msgid") or ""),
                int(item.get("index") or 0),
            ),
        )
        events: List[PairingEvent] = []
        n = len(ordered)
        i = 0
        while i < n:
            current = ordered[i]
            if int(current.get("sender_type") or 0) != SENDER_TYPE_CUSTOMER:
                i += 1
                continue
            # 内层向前扫描：找到第一条 sender_type∈{1,2} 的回复
            j = i + 1
            while j < n and int(ordered[j].get("sender_type") or 0) not in (
                SENDER_TYPE_BOT,
                SENDER_TYPE_STAFF,
            ):
                j += 1
            if j < n:
                reply = ordered[j]
                duration_ms = int(reply.get("msgtime") or 0) - int(current.get("msgtime") or 0)
                duration_sec = max(duration_ms // 1000, 0)
                events.append(
                    self._build_event(
                        current=current,
                        reply=reply,
                        duration_sec=duration_sec,
                        bucket=self._bucket_of(duration_sec),
                    )
                )
                i = j + 1
            else:
                # 剩余消息流无任何机器人/员工回复：本回合 unanswered，吸收后续客户消息
                events.append(
                    self._build_event(
                        current=current,
                        reply=None,
                        duration_sec=None,
                        bucket="unanswered",
                    )
                )
                i = n
        return events

    @staticmethod
    def _bucket_of(seconds: int) -> str:
        """
        按秒数归入已回复分桶，边界值归下界。

        :param seconds: 回复时长（秒）
        :type seconds: int
        :return: 分桶名
        :rtype: str
        """
        if seconds < 60:
            return "under_1"
        if seconds < 300:
            return "1_5"
        if seconds < 900:
            return "5_15"
        if seconds < 1800:
            return "15_30"
        return "over_30"

    @staticmethod
    def _build_event(
        current: Dict[str, Any],
        reply: Optional[Dict[str, Any]],
        duration_sec: Optional[int],
        bucket: str,
    ) -> PairingEvent:
        """
        根据客户问题消息与回复消息（可空）构造一条回合事件。

        :param current: 客户问题消息字典
        :param reply: 回复消息字典，未回复时为 None
        :param duration_sec: 回复时长（秒），未回复为 None
        :param bucket: 分桶名
        :return: 回合事件
        :rtype: PairingEvent
        """
        return PairingEvent(
            customer_wx_user_id=str(
                current.get("from_user") or current.get("wx_user_id") or current.get("from_user_id") or ""
            ),
            question_msgid=str(current.get("msgid") or ""),
            question_msgtime=int(current.get("msgtime") or 0),
            question_content=(current.get("content") or None),
            reply_msgid=(str(reply.get("msgid") or "") if reply else None),
            reply_msgtime=(int(reply.get("msgtime") or 0) if reply else None),
            reply_duration_seconds=duration_sec,
            responder_type=(int(reply.get("sender_type") or 0) if reply else None),
            bucket=bucket,
        )
