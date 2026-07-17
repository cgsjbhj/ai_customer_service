#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: serializers.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: TaskMessage 的 Protobuf 序列化/反序列化封装, 供生产者发布与消费者消费时复用

from typing import Any, Dict

from proto.task_message_pb2 import TaskMessage


def serialize_task_message(payload: Dict[str, Any]) -> bytes:
    """
    将任务字段字典序列化为 TaskMessage 的 protobuf 字节串

    :param payload: 任务字段字典, 需包含 session_id / agent_id / user_id / question_seq_id /
                    question / question_at / request_id / callback_url
    :type payload: Dict[str, Any]
    :return: protobuf 序列化后的字节串, 可直接作为 Redis Stream 消息体发布
    :rtype: bytes
    """
    msg = TaskMessage(
        session_id=str(payload.get("session_id", "")),
        agent_id=str(payload.get("agent_id", "")),
        user_id=int(payload.get("user_id", 0)),
        question_seq_id=int(payload.get("question_seq_id", 0)),
        question=str(payload.get("question", "")),
        question_at=int(payload.get("question_at", 0)),
        request_id=str(payload.get("request_id", "")),
        callback_url=str(payload.get("callback_url", "")),
    )
    return msg.SerializeToString()


def deserialize_task_message(data: bytes) -> TaskMessage:
    """
    将 protobuf 字节串反序列化为 TaskMessage 对象

    :param data: protobuf 序列化字节串 (由 serialize_task_message 产出)
    :type data: bytes
    :return: 反序列化得到的 TaskMessage 对象, 调用方可直接读取各字段
    :rtype: TaskMessage
    """
    msg = TaskMessage()
    msg.ParseFromString(data)
    return msg
