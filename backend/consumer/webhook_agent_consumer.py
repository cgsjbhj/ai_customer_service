#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者 — JSON 解包 → call_agent() → 适配器回发 → PG 写入 (含图片 COS 上传+file_record 登记)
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
        消费 webhook 任务: call_agent → 适配器回发 → PG 写入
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

        # 通过适配器回发
        cfg = webhook_config.resolve(robot_key)
        if cfg is None:
            raise PermanentConsumerError("robotKey 配置未找到: {}".format(robot_key))

        adapter = YJYAdapter(robot_key, cfg)
        msg_type_str = "image" if (msg_type == 7 and pic) else "text"
        send_ok = await adapter.send_message(reply, conversation_id, is_group_chat, msg_type_str, pic)
        if send_ok:
            logger.info(
                f"webhook 回发成功: robot_key={robot_key}, conversation_id={conversation_id}, "
                f"msg_type_str={msg_type_str}"
            )
        else:
            logger.error(
                f"webhook 回发失败: robot_key={robot_key}, conversation_id={conversation_id}, "
                f"msg_type_str={msg_type_str}"
            )

        # PG 写入
        async with AsyncSessionLocal() as db:
            await _write_conversation(db, session_id, agent_id, content, reply, client, user_id)
        logger.info(f"webhook 消费完成: session_id={session_id}, conversation_id={conversation_id}")


async def _write_conversation(
    db: AsyncSession,
    session_id: str,
    agent_id: str,
    content: str,
    reply: str,
    client: str,
    user_id: int,
) -> None:
    """
    写入 Conversation 表: 新建或追加

    落库时写入来源标识 client 与外部用户 user_id (=senderId 原值)。
    外部用户身份通过 senderId 关联, 不再硬编码 user_id=0。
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
            user_id=user_id,
            agent_id=agent_id,
            client=client,
            title=content[:10] or "新对话",
            messages_json=[],
        )
        db.add(conv)
        await db.flush()

    msgs: List[Dict] = list(conv.messages_json or [])
    import time

    now_ms = int(time.time() * 1000)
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
