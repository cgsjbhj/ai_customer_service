#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: webhook_agent_consumer.py
# @Author: 金松
# @Date: 2026/8/4
# @Desc: Webhook 消费者 — JSON 解包 → 回声丢弃 → robotKey 解析 → call_agent() → PG 写入 → 适配器回发
import json
from typing import Any, ClassVar, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.yjy_adapter import YJYAdapter
from app.agents.runner import call_agent
from app.core.database import AsyncSessionLocal
from app.core.webhook_config import webhook_config
from app.models.conversation import Conversation
from app.services.webhook_service import WebhookService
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

        # 加载同会话已回答问答对作 LLM 上下文 (无锁读, 见 _load_history 文档)
        history = await _load_history(session_id)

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

        # 回复后刷新会话映射 TTL (仅续期不复活; 落库+回发已完成, 刷新异常必须吞掉——
        # 外抛会触发 RETRY 重投, 导致重复落库重复回发, 违反本消费者全路径零 RETRY)
        try:
            refreshed = await WebhookService().refresh_session_ttl(conversation_id)
            logger.info(f"webhook 回复后刷新会话映射 TTL: conversation_id={conversation_id}, refreshed={refreshed}")
        except Exception:
            logger.exception(f"webhook 回复后刷新会话映射 TTL 失败(忽略): conversation_id={conversation_id}")

        logger.info(f"webhook 消费完成: session_id={session_id}, conversation_id={conversation_id}")


async def _load_history(session_id: str) -> List[Dict[str, Any]]:
    """
    无锁加载会话已回答问答对作为 LLM 上下文

    MUST NOT 使用行锁: 行锁将在 LLM 调用 (数秒) 期间持有, 阻塞同群并发消息落库;
    读到稍旧快照对上下文构建无害。仅收 answer 非空项 (未回答项不构成有效上下文)。

    :param session_id: 会话 ID
    :type session_id: str
    :return: [{"question": ..., "answer": ...}] 列表, 会话不存在时为空列表
    :rtype: List[Dict[str, Any]]
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Conversation).where(
                Conversation.session_id == session_id,
                Conversation.is_deleted == 0,
            )
        )
        conv = result.scalar_one_or_none()
        if conv is None:
            return []
        return [
            {"question": m.get("question", ""), "answer": m.get("answer", "")}
            for m in (conv.messages_json or [])
            if m.get("answer")
        ]


async def _select_conversation_for_update(db: AsyncSession, session_id: str) -> Optional[Conversation]:
    """
    按 session_id 加行锁查询未删除会话

    SELECT ... FOR UPDATE 串行化同会话并发追加, 防止 messages_json 读-改-写丢失更新
    (对齐 repositories/conversation.py append_message 的行锁写法)。

    :param db: 数据库会话
    :type db: AsyncSession
    :param session_id: 会话 ID
    :type session_id: str
    :return: 会话对象, 不存在返回 None
    :rtype: Optional[Conversation]
    """
    result = await db.execute(
        select(Conversation)
        .where(
            Conversation.session_id == session_id,
            Conversation.is_deleted == 0,
        )
        .with_for_update()
    )
    return result.scalar_one_or_none()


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

    并发安全 (design Decision 6):
    - 行锁串行化已存在会话的追加;
    - FOR UPDATE 对不存在的行无间隙锁, 并发首条消息靠 session_id 唯一约束兜底:
      INSERT 撞 IntegrityError 时 savepoint 已自动回滚, 重查后走追加分支,
      本条回复不丢弃 (DROP 后消息被 XDEL 永不重投, 用户将收不到回复)。
    """
    conv = await _select_conversation_for_update(db, session_id)
    if conv is None:
        new_conv = Conversation(
            session_id=session_id,
            user_id=conversation_id,
            agent_id=agent_id,
            client=client,
            title=content[:10] or "新对话",
            messages_json=[],
        )
        try:
            async with db.begin_nested():
                db.add(new_conv)
                await db.flush()
            conv = new_conv
        except IntegrityError:
            # 并发首条消息: 先到方已提交建行, 重查 (READ COMMITTED 新快照可见) 走追加
            conv = await _select_conversation_for_update(db, session_id)
            if conv is None:
                raise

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
