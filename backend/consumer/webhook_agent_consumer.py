#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者 — JSON 解包 → 回声丢弃 → robotKey 解析 → call_agent() → PG 写入 → 适配器回发
import json
from typing import Any, ClassVar, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.yjy_adapter import YJYAdapter
from app.agents.runner import call_agent
from app.core.database import AsyncSessionLocal
from app.core.webhook_config import webhook_config
from app.models.conversation import Conversation
from consumer.base_consumer import BaseConsumer, PermanentConsumerError
from consumer.queue_names import WEBHOOK_AGENT_TASK_QUEUE
from utils.logger_setup import logger, set_request_id
from utils.time_utils import _now_ms


class WebhookAgentConsumer(BaseConsumer):
    """消费 webhook JSON 任务并回发到外部系统。"""

    queue_name: ClassVar[str] = WEBHOOK_AGENT_TASK_QUEUE
    max_workers: ClassVar[int] = 50

    def unpack_message(self, raw_message: bytes) -> Dict[str, Any]:
        """
        将 JSON 字节解包为任务字典
        :param raw_message: JSON 字节串
        :type raw_message: bytes
        :return: 任务字典
        :rtype: Dict[str, Any]
        """
        return json.loads(raw_message.decode("utf-8"))

    async def process_message(self, payload: Any) -> None:
        """
        消费 webhook 任务: 回声丢弃 → robotKey 解析(fail-fast) → call_agent → PG 写入 → 适配器回发
        :param payload: 任务字典
        :type payload: Any
        :return: None
        :rtype: None
        """
        task: Dict[str, Any] = payload
        session_id = task.get("session_id", "")
        agent_id = task.get("agent_id", "customer_service")
        robot_key = task.get("robot_key", "")
        send_source = task.get("send_source", 1)
        conversation_id = task.get("conversation_id", "")
        content = task.get("content", "")
        user_id = task.get("user_id", 0)
        client = task.get("client", "")
        msg_type = task.get("msg_type", 1)
        pic = task.get("pic", "")
        is_group_chat = task.get("is_group_chat", False)
        history = task.get("history", [])
        message_id = task.get("message_id", "")

        set_request_id(session_id)
        logger.info(
            f"webhook 消费开始: session_id={session_id}, agent_id={agent_id}, robot_key={robot_key}, "
            f"send_source={send_source}, conversation_id={conversation_id}, message_id={message_id}, "
            f"msg_type={msg_type}, is_group_chat={is_group_chat}, "
            f"content={content[:50]}(len={len(content)}), pic={'yes' if pic else 'no'}"
        )

        # 回声任务丢弃: gm- 前缀为本系统机器人发出消息被有机云回推 (清 stream 内积压存量), 直接完成
        if message_id.startswith("gm-"):
            logger.warning(
                f"webhook 回声任务丢弃: message_id={message_id}, session_id={session_id}, "
                f"conversation_id={conversation_id}"
            )
            return

        # robotKey 解析前置 (fail-fast): 配置缺失是确定性失败, 提前避免无效 LLM 调用与「已落库却被丢弃」的矛盾
        cfg = webhook_config.resolve(robot_key)
        if cfg is None:
            raise PermanentConsumerError("robotKey 配置未找到: {}".format(robot_key))

        start_ms = _now_ms()
        try:
            reply = await call_agent(agent_id, session_id, user_id, history, content)
        except Exception as exc:
            logger.exception(f"call_agent 失败: session_id={session_id}")
            raise PermanentConsumerError("call_agent 异常") from exc
        reply_text = str(reply or "")
        logger.info(
            f"webhook call_agent 完成: session_id={session_id}, duration={_now_ms() - start_ms}ms, "
            f"reply={reply_text[:50]}(len={len(reply_text)})"
        )

        # PG 写入 (先于回发: 落库失败时不可撤回的外部推送尚未发生)
        try:
            async with AsyncSessionLocal() as db:
                await _write_conversation(db, session_id, agent_id, content, reply, client, conversation_id)
        except Exception as exc:
            logger.exception(f"webhook 落库失败: session_id={session_id}, conversation_id={conversation_id}")
            raise PermanentConsumerError("落库异常") from exc
        logger.info(f"webhook 落库完成: session_id={session_id}, conversation_id={conversation_id}")

        # 通过适配器回发 (httpx 网络异常一并收敛为永久失败, 本消费者全路径零 RETRY)
        adapter = YJYAdapter(robot_key, cfg)
        msg_type_str = "image" if (msg_type == 7 and pic) else "text"
        try:
            send_ok = await adapter.send_message(reply, conversation_id, is_group_chat, msg_type_str, pic)
        except Exception as exc:
            logger.exception(f"webhook 回发异常: robot_key={robot_key}, conversation_id={conversation_id}")
            raise PermanentConsumerError("回发异常") from exc
        if send_ok:
            logger.info(
                f"webhook 回发成功: robot_key={robot_key}, conversation_id={conversation_id}, "
                f"msg_type_str={msg_type_str}"
            )
        else:
            # 业务失败 (HTTP 通、业务码非成功): 回复已落库, 按成功终态确认, 不重试不回滚
            logger.error(
                f"webhook 回发业务失败(已落库): robot_key={robot_key}, conversation_id={conversation_id}, "
                f"msg_type_str={msg_type_str}"
            )
        logger.info(f"webhook 消费完成: session_id={session_id}, conversation_id={conversation_id}")


async def _write_conversation(
    db: AsyncSession,
    session_id: str,
    agent_id: str,
    content: str,
    reply: str,
    client: str,
    conversation_id: str,
) -> None:
    """
    写入 Conversation 表: 新建或追加

    user_id 列存 conversation_id 原值 (如 R:10742606173158961, 群会话维度归属),
    不使用任务载荷的 user_id (senderId) —— 列为 String(64), 载荷 senderId 为 64 位整数会溢出 int32。
    落库值由消费者从任务的 conversation_id 字段决定 (design Decision 2: payload 契约不变)。
    """
    result = await db.execute(
        select(Conversation).where(
            Conversation.session_id == session_id,
            Conversation.is_deleted == 0,
        )
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        conv = Conversation(
            session_id=session_id,
            user_id=conversation_id,
            agent_id=agent_id,
            client=client,
            title=content[:10] or "新对话",
            messages_json=[],
        )
        db.add(conv)
        await db.flush()

    msgs: List[Dict] = list(conv.messages_json or [])
    now_ms = _now_ms()
    pair = {
        "question_seq_id": len(msgs) + 1,
        "question": content,
        "question_at": now_ms,
        "answer_seq_id": len(msgs) + 1,
        "answer": reply,
        "answer_at": now_ms,
        "duration_ms": 0,
    }
    msgs.append(pair)
    conv.messages_json = msgs
    await db.commit()
