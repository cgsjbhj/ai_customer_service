#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: chat_ws.py
# @Author: 金松
# @Date: 2026/7/17
# @Desc: 对话 WebSocket 端点 - msgpack 二进制帧、鉴权状态机、消息收发、应用层心跳保活

import asyncio
from typing import Any, Dict, List, Optional
from uuid import uuid4

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.agents.runner import call_agent
from app.core.config import settings
from app.core.constants import ErrorCode
from app.core.database import AsyncSessionLocal
from app.core.redis import get_redis_client
from app.models.conversation import Conversation
from app.models.user import User
from app.repositories.conversation import ConversationRepository
from app.repositories.user import UserRepository
from app.schemas.ws import (
    MSG_TYPE_AUTH,
    MSG_TYPE_MESSAGE,
    MSG_TYPE_PING,
    MSG_TYPE_PONG,
    MSG_TYPE_REPLY,
    build_envelope,
    pack_msg,
    unpack_msg,
)
from app.services.token_service import TokenService
from app.utils.security import decode_access_token
from utils.constants import PERSIST_STREAM
from utils.logger_setup import logger
from utils.producer import RedisStreamProducer
from utils.time_utils import _now_ms

router = APIRouter()

# 空闲超时 (秒): 90s 未收到任何客户端消息判定半开连接并关闭
IDLE_TIMEOUT: int = 90

# 持久化任务生产者 (第3条+消息异步追加到 persist_stream)
_persist_producer: RedisStreamProducer = RedisStreamProducer(stream=PERSIST_STREAM)


async def _send(
    ws: WebSocket,
    msg_type: str,
    code: int = ErrorCode.SUCCESS,
    msg: str = "ok",
    data: Optional[Dict[str, Any]] = None,
) -> None:
    """
    发送统一信封 msgpack 帧

    :param ws: WebSocket 连接
    :type ws: WebSocket
    :param msg_type: 消息语义类型
    :type msg_type: str
    :param code: 业务码, 0=成功
    :type code: int
    :param msg: 人类可读描述
    :type msg: str
    :param data: 业务负载, 失败时 None
    :type data: Optional[Dict[str, Any]]
    """
    await ws.send_bytes(pack_msg(build_envelope(msg_type, code, msg, data)))


async def _authenticate(token: Optional[Any]) -> Optional[User]:
    """
    解析 access token 并校验 type/device/Redis 会话后加载用户 (M1, spec: WebSocket 握手校验会话)

    校验顺序 (与 get_current_user 对齐):
      1. token 缺失/无效/过期 -> None
      2. type != "access" -> None (拒 refresh_token 走 WS 握手, D5)
      3. 无 device_id -> None
      4. 用户不存在/已禁用 -> None
      5. Redis 会话不存在 (已吊销) -> None

    :param token: JWT access token
    :type token: Optional[Any]
    :return: 用户实例, 失败返回 None
    :rtype: Optional[User]
    """
    if not isinstance(token, str) or not token:
        return None
    try:
        payload = decode_access_token(token)
        user_id = int(payload.get("sub"))
    except (jwt.ExpiredSignatureError, jwt.PyJWTError, TypeError, ValueError):
        return None
    if payload.get("type") != "access":
        return None
    device_id = payload.get("device_id")
    if not device_id:
        return None
    # 会话校验: device_id 对应 Redis 会话 key 已被删除 (吊销) 则拒绝 (spec: WS 握手校验会话)
    redis = await get_redis_client()
    token_service = TokenService(redis)
    if not await token_service.session_exists(user_id, device_id):
        return None
    async with AsyncSessionLocal() as db:
        user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        return None
    return user


async def _resolve_resume(user_id: int, session_id: str) -> bool:
    """
    续聊校验: session_id 对应的未删除会话是否属于该用户

    :param user_id: 用户 ID
    :type user_id: int
    :param session_id: 会话 ID
    :type session_id: str
    :return: 属于该用户返回 True
    :rtype: bool
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Conversation).where(
                Conversation.session_id == session_id,
                Conversation.user_id == str(user_id),
                Conversation.is_deleted == 0,
            )
        )
        return result.scalar_one_or_none() is not None


@router.websocket("/ws/chat")
async def chat_ws(ws: WebSocket) -> None:
    """
    对话 WebSocket 主循环: 鉴权状态机 + msgpack 收发 + 心跳 + 消息往返

    状态机: 连接后 UNAUTHENTICATED 仅接受 auth 帧; 鉴权通过转 AUTHENTICATED。
    """
    await ws.accept()
    state: Dict[str, Any] = {
        "authed": False,
        "user_id": None,
        "session_id": str(uuid4()),
        "resume": False,
        "agent_id": "customer_service",
        "agent_locked": False,
        "pending": [],
    }
    try:
        while True:
            raw = await asyncio.wait_for(ws.receive_bytes(), timeout=IDLE_TIMEOUT)
            try:
                msg = unpack_msg(raw)
            except Exception:
                continue
            mtype = msg.get("type")
            if not state["authed"]:
                if mtype == MSG_TYPE_AUTH:
                    await _handle_auth(ws, msg, state)
                continue
            if mtype == MSG_TYPE_MESSAGE:
                await _handle_message(ws, msg, state)
            elif mtype == MSG_TYPE_PING:
                await _send(ws, MSG_TYPE_PONG)
    except WebSocketDisconnect:
        logger.info("WS 断开: user_id={}", state.get("user_id"))
    except asyncio.TimeoutError:
        logger.info("WS 空闲超时关闭: user_id={}", state.get("user_id"))
    except Exception:
        logger.exception("WS 异常: user_id={}", state.get("user_id"))


async def _handle_auth(ws: WebSocket, msg: Dict[str, Any], state: Dict[str, Any]) -> None:
    """
    处理 auth 帧: 鉴权 + 返回欢迎语; 续聊校验 session_id 归属

    :param ws: WebSocket 连接
    :type ws: WebSocket
    :param msg: auth 消息字典 (含 token, 可选 session_id)
    :type msg: Dict[str, Any]
    :param state: 连接级状态
    :type state: Dict[str, Any]
    """
    user = await _authenticate(msg.get("token"))
    if user is None:
        await _send(ws, MSG_TYPE_AUTH, ErrorCode.UNAUTHORIZED, "认证失败,请重新登录", None)
        await ws.close()
        return
    state["authed"] = True
    state["user_id"] = user.id

    data: Dict[str, Any] = {"welcome": settings.WELCOME_MESSAGE}
    session_id_param = msg.get("session_id")
    if session_id_param:
        if await _resolve_resume(user.id, session_id_param):
            state["session_id"] = session_id_param
            state["resume"] = True
            data["session_id"] = session_id_param
            # 加载历史消息到内存, 供后续 call_agent 上下文
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(Conversation).where(
                        Conversation.session_id == session_id_param,
                        Conversation.user_id == str(user.id),
                        Conversation.is_deleted == 0,
                    )
                )
                resume_conv = result.scalar_one_or_none()
                if resume_conv:
                    state["pending"] = list(resume_conv.messages_json or [])
                    # 续聊锁定: 会话原 agent 作为连接级 agent, 不可变
                    state["agent_id"] = resume_conv.agent_id or "customer_service"
                    state["agent_locked"] = True
        else:
            state["authed"] = False
            state["user_id"] = None
            await _send(ws, MSG_TYPE_AUTH, ErrorCode.UNAUTHORIZED, "会话不存在或无权访问", None)
            await ws.close()
            return
    await _send(ws, MSG_TYPE_AUTH, ErrorCode.SUCCESS, "ok", data)


async def _handle_message(ws: WebSocket, msg: Dict[str, Any], state: Dict[str, Any]) -> None:
    """
    处理 message 帧: 内存历史 + call_agent + reply

    持久化扩展点: 第2条消息同步建会话壳 (2.2), 第3条+异步追加 (2.3)。

    :param ws: WebSocket 连接
    :type ws: WebSocket
    :param msg: message 消息字典 (含 content / msg_id / 可选 agent_id)
    :type msg: Dict[str, Any]
    :param state: 连接级状态
    :type state: Dict[str, Any]
    """
    content = msg.get("content")
    msg_id = msg.get("msg_id", "")
    if not isinstance(content, str) or not content:
        await _send(
            ws,
            MSG_TYPE_REPLY,
            ErrorCode.INVALID_REQUEST,
            "消息内容不能为空",
            {"msg_id": msg_id},
        )
        return
    # 新建场景首条消息锁定 agent (仅首条), 续聊场景已在 auth 锁定
    if not state["agent_locked"]:
        state["agent_id"] = msg.get("agent_id") or "customer_service"
        state["agent_locked"] = True
    agent_id = state["agent_id"]
    history: List[Dict[str, Any]] = state["pending"]

    question_at = _now_ms()
    try:
        reply_content = await call_agent(agent_id, state["session_id"], state["user_id"], history, content)
    except Exception:
        logger.exception("call_agent 异常: session_id={}", state["session_id"])
        await _send(
            ws,
            MSG_TYPE_REPLY,
            ErrorCode.INTERNAL_ERROR,
            "系统繁忙,请稍后再试",
            {"msg_id": msg_id},
        )
        return
    answer_at = _now_ms()
    seq = len(state["pending"]) + 1
    pair: Dict[str, Any] = {
        "question_seq_id": seq,
        "question": content,
        "question_at": question_at,
        "answer_seq_id": seq,
        "answer": reply_content,
        "answer_at": answer_at,
        "duration_ms": answer_at - question_at,
    }
    state["pending"].append(pair)

    # 第2条消息 (新建场景): 同步建会话壳, 含第1+2条, 保证会话列表读己写一致
    if not state["resume"] and len(state["pending"]) == 2:
        async with AsyncSessionLocal() as db:
            await ConversationRepository(db).create_with_messages(
                session_id=state["session_id"],
                user_id=str(state["user_id"]),
                agent_id=agent_id,
                title=content[:10] or "新对话",
                messages=state["pending"],
            )
            await db.commit()
    elif state["resume"] or len(state["pending"]) >= 3:
        # 第3条+消息 (新建场景) 或续聊场景所有消息: 发 persist 任务异步追加 (行锁防丢失更新)
        await _persist_producer.publish_json(
            {
                "session_id": state["session_id"],
                "user_id": state["user_id"],
                "pair": pair,
            }
        )

    data: Dict[str, Any] = {"msg_id": msg_id}
    data.update(pair)
    # session_id 对外公开时机: 新建场景第2条起; 续聊场景始终
    if state["resume"] or len(state["pending"]) >= 2:
        data["session_id"] = state["session_id"]
    await _send(ws, MSG_TYPE_REPLY, ErrorCode.SUCCESS, "ok", data)
