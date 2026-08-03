#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_group_daily_chat_summary_service.py
# @Author: 测试
# @Date: 2026/7/30
# @Desc: 群日聊天运营摘要 Service 单元测试 — 覆盖纯函数方法、process_record 状态机与批量处理

from datetime import date
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_record import ChatRecordDay
from app.schemas.group_daily_chat_summary import (
    CustomerIssue,
    FollowUp,
    GroupDailyChatSummaryContent,
    Risk,
    ServiceAction,
)
from app.services.group_daily_chat_summary import (
    MAX_RETRY_COUNT,
    GroupDailyChatSummaryService,
)


def _make_message(
    msgid: str = "m1",
    from_user: str = "u1",
    from_user_name: str = "用户1",
    msgtype: str = "text",
    content: str = "你好",
    msgtime: int = 1_000,
    sender_type: int = 0,
) -> Dict[str, Any]:
    """构造单条原始消息。"""
    return {
        "msgid": msgid,
        "from_user": from_user,
        "from_user_name": from_user_name,
        "msgtype": msgtype,
        "content": content,
        "msgtime": msgtime,
        "sender_type": sender_type,
    }


def _make_record(
    messages: List[Dict[str, Any]],
    collect_date: date = date(2026, 7, 29),
    roomid: str = "room_1",
    room_name: str = "测试群",
) -> ChatRecordDay:
    """构造一个群日源记录。"""
    return ChatRecordDay(
        collect_date=collect_date,
        roomid=roomid,
        room_name=room_name,
        message_count=len(messages),
        messages_json=messages,
    )


class TestNormalizeMessages:
    """normalize_messages — 规范化与稳定排序"""

    def test_drops_message_without_msgid(self, db_session: AsyncSession) -> None:
        """缺 msgid 的消息被丢弃"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [_make_message(msgid=""), _make_message(msgid="m1")]
        result = service.normalize_messages(messages)
        assert len(result) == 1
        assert result[0]["msgid"] == "m1"

    def test_image_message_without_content_keeps_placeholder(self, db_session: AsyncSession) -> None:
        """图片消息无 content 时使用占位文本"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [_make_message(msgid="m1", msgtype="image", content=None)]
        result = service.normalize_messages(messages)
        assert result[0]["content"] == "【图片】"

    def test_text_message_without_content_dropped(self, db_session: AsyncSession) -> None:
        """文本消息无 content 被丢弃"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [_make_message(msgid="m1", msgtype="text", content=None)]
        result = service.normalize_messages(messages)
        assert result == []

    def test_falls_back_to_from_user_when_name_missing(self, db_session: AsyncSession) -> None:
        """缺 from_user_name 时退回到 from_user"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [_make_message(msgid="m1", from_user_name=None, from_user="raw_uid")]
        result = service.normalize_messages(messages)
        assert result[0]["sender"] == "raw_uid"

    def test_sorted_by_msgtime_then_msgid(self, db_session: AsyncSession) -> None:
        """按 msgtime 升序排序，时间相同再按 msgid"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [
            _make_message(msgid="b", msgtime=2),
            _make_message(msgid="a", msgtime=1),
            _make_message(msgid="c", msgtime=1),
        ]
        result = service.normalize_messages(messages)
        assert [item["msgid"] for item in result] == ["a", "c", "b"]


class TestSourceFingerprint:
    """source_fingerprint — SHA-256 稳定指纹"""

    def test_same_input_same_fingerprint(self, db_session: AsyncSession) -> None:
        """相同输入指纹一致"""
        service = GroupDailyChatSummaryService(db_session)
        messages = [_make_message(msgid="m1")]
        assert service.source_fingerprint(messages) == service.source_fingerprint(messages)

    def test_different_input_different_fingerprint(self, db_session: AsyncSession) -> None:
        """不同输入指纹不同"""
        service = GroupDailyChatSummaryService(db_session)
        a = service.source_fingerprint([_make_message(msgid="m1")])
        b = service.source_fingerprint([_make_message(msgid="m2")])
        assert a != b

    def test_fingerprint_is_sha256_hex(self, db_session: AsyncSession) -> None:
        """指纹是 64 位十六进制字符串"""
        service = GroupDailyChatSummaryService(db_session)
        fingerprint = service.source_fingerprint([_make_message(msgid="m1")])
        assert len(fingerprint) == 64
        assert all(char in "0123456789abcdef" for char in fingerprint)


class TestChunks:
    """_chunks — 超长会话切分"""

    def test_single_chunk_when_small(self, db_session: AsyncSession) -> None:
        """小消息集只产出一个片段"""
        service = GroupDailyChatSummaryService(db_session)
        messages = service.normalize_messages([_make_message(msgid="m1")])
        assert len(service._chunks(messages)) == 1

    def test_split_when_over_limit(self, db_session: AsyncSession) -> None:
        """超过字符预算时按消息边界切分"""
        service = GroupDailyChatSummaryService(db_session)
        big_content = "x" * 5000
        messages = service.normalize_messages([_make_message(msgid=f"m{i}", content=big_content) for i in range(20)])
        chunks = service._chunks(messages)
        assert len(chunks) > 1
        # 每条消息保持完整，不会拆分到两条 chunk
        flat = [item for chunk in chunks for item in chunk]
        assert {item["msgid"] for item in flat} == {item["msgid"] for item in messages}


class TestValidateEvidence:
    """_validate_evidence — 证据校验"""

    def test_removes_invalid_evidence_ids(self, db_session: AsyncSession) -> None:
        """不属于有效集合的 evidence id 被移除"""
        service = GroupDailyChatSummaryService(db_session)
        summary = GroupDailyChatSummaryContent(
            overview="概览",
            customer_issues=[
                CustomerIssue(
                    title="问题",
                    detail="详情",
                    priority="low",
                    evidence_message_ids=["valid", "invalid"],
                )
            ],
        )
        result = service._validate_evidence(summary, {"valid"})
        assert result.customer_issues[0].evidence_message_ids == ["valid"]

    def test_drops_item_without_valid_evidence(self, db_session: AsyncSession) -> None:
        """没有有效证据的条目被整体移除"""
        service = GroupDailyChatSummaryService(db_session)
        summary = GroupDailyChatSummaryContent(
            customer_issues=[
                CustomerIssue(
                    title="无证据",
                    detail="x",
                    priority="low",
                    evidence_message_ids=["unknown"],
                )
            ],
            service_actions=[ServiceAction(action="动作", outcome="结果", evidence_message_ids=["ok"])],
        )
        result = service._validate_evidence(summary, {"ok"})
        assert result.customer_issues == []
        assert len(result.service_actions) == 1

    def test_applies_to_all_categories(self, db_session: AsyncSession) -> None:
        """customer_issues / service_actions / follow_ups / risks 均参与校验"""
        service = GroupDailyChatSummaryService(db_session)
        summary = GroupDailyChatSummaryContent(
            follow_ups=[FollowUp(item="待办", priority="low", evidence_message_ids=["a", "b"])],
            risks=[Risk(description="风险", level="high", evidence_message_ids=["b"])],
        )
        result = service._validate_evidence(summary, {"a", "b"})
        assert result.follow_ups[0].evidence_message_ids == ["a", "b"]
        assert result.risks[0].evidence_message_ids == ["b"]


class TestProcessRecord:
    """process_record — 状态机与幂等"""

    async def test_empty_messages_succeeds_without_llm_invoke(self, db_session: AsyncSession) -> None:
        """空消息集直接产出空摘要，不调用 LLM ainvoke"""
        mock_llm = MagicMock()
        mock_llm.model_name = "test-model"
        mock_llm.ainvoke = AsyncMock(side_effect=AssertionError("空消息不应调用 ainvoke"))
        with patch("app.services.group_daily_chat_summary.get_llm", return_value=mock_llm):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([])
            outcome = await service.process_record(record)
        assert outcome == "succeeded"

    async def test_first_time_success_persists_summary(self, db_session: AsyncSession) -> None:
        """首次生成成功后状态为 succeeded，且 summary_json 被写入"""
        mock_llm = MagicMock()
        mock_llm.model_name = "test-model"
        valid_json = GroupDailyChatSummaryContent(
            overview="概览",
            customer_issues=[
                CustomerIssue(
                    title="问题",
                    detail="详情",
                    priority="high",
                    evidence_message_ids=["m1"],
                )
            ],
        )
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=valid_json.model_dump_json()))
        with patch("app.services.group_daily_chat_summary.get_llm", return_value=mock_llm):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            outcome = await service.process_record(record)
        assert outcome == "succeeded"
        from app.repositories.group_daily_chat_summary import (
            GroupDailyChatSummaryRepository,
        )

        saved = await GroupDailyChatSummaryRepository(db_session).get_by_date_and_room(
            record.collect_date,
            record.roomid,
        )
        assert saved is not None
        assert saved.status == "succeeded"
        assert saved.summary_json is not None
        assert saved.model_name == "test-model"

    async def test_skipped_when_succeeded_with_same_fingerprint(self, db_session: AsyncSession) -> None:
        """同指纹且已 succeeded 直接跳过"""
        with patch("app.services.group_daily_chat_summary.get_llm", side_effect=AssertionError):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            # 预置一条 succeeded 摘要，指纹需与本次一致
            normalized = service.normalize_messages(record.messages_json)
            fingerprint = service.source_fingerprint(normalized)
            from app.models.group_daily_chat_summary import GroupDailyChatSummary

            db_session.add(
                GroupDailyChatSummary(
                    collect_date=record.collect_date,
                    roomid=record.roomid,
                    room_name=record.room_name,
                    source_message_count=len(normalized),
                    source_fingerprint=fingerprint,
                    status="succeeded",
                )
            )
            await db_session.commit()
            outcome = await service.process_record(record)
        assert outcome == "skipped"

    async def test_skipped_when_generating_with_same_fingerprint(self, db_session: AsyncSession) -> None:
        """同指纹且 generating 中直接跳过"""
        with patch("app.services.group_daily_chat_summary.get_llm", side_effect=AssertionError):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            normalized = service.normalize_messages(record.messages_json)
            fingerprint = service.source_fingerprint(normalized)
            from app.models.group_daily_chat_summary import GroupDailyChatSummary

            db_session.add(
                GroupDailyChatSummary(
                    collect_date=record.collect_date,
                    roomid=record.roomid,
                    room_name=record.room_name,
                    source_message_count=len(normalized),
                    source_fingerprint=fingerprint,
                    status="generating",
                )
            )
            await db_session.commit()
            outcome = await service.process_record(record)
        assert outcome == "skipped"

    async def test_skipped_when_retry_exhausted_same_fingerprint(self, db_session: AsyncSession) -> None:
        """重试次数耗尽且指纹未变直接跳过"""
        with patch("app.services.group_daily_chat_summary.get_llm", side_effect=AssertionError):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            normalized = service.normalize_messages(record.messages_json)
            fingerprint = service.source_fingerprint(normalized)
            from app.models.group_daily_chat_summary import GroupDailyChatSummary

            db_session.add(
                GroupDailyChatSummary(
                    collect_date=record.collect_date,
                    roomid=record.roomid,
                    room_name=record.room_name,
                    source_message_count=len(normalized),
                    source_fingerprint=fingerprint,
                    status="failed",
                    retry_count=MAX_RETRY_COUNT,
                )
            )
            await db_session.commit()
            outcome = await service.process_record(record)
        assert outcome == "skipped"

    async def test_failed_when_model_output_invalid(self, db_session: AsyncSession) -> None:
        """LLM 返回非法 JSON 时记为 failed 且 last_error 标记 invalid_model_output"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content="not-json"))
        with patch("app.services.group_daily_chat_summary.get_llm", return_value=mock_llm):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            outcome = await service.process_record(record)
        assert outcome == "failed"
        from app.repositories.group_daily_chat_summary import (
            GroupDailyChatSummaryRepository,
        )

        saved = await GroupDailyChatSummaryRepository(db_session).get_by_date_and_room(
            record.collect_date,
            record.roomid,
        )
        assert saved is not None
        assert saved.status == "failed"
        assert saved.last_error == "invalid_model_output"
        assert saved.retry_count == 1

    async def test_failed_when_llm_raises(self, db_session: AsyncSession) -> None:
        """LLM 抛异常时记为 failed，last_error 为异常类名"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(side_effect=RuntimeError("upstream down"))
        with patch("app.services.group_daily_chat_summary.get_llm", return_value=mock_llm):
            service = GroupDailyChatSummaryService(db_session)
            record = _make_record([_make_message(msgid="m1")])
            outcome = await service.process_record(record)
        assert outcome == "failed"
        from app.repositories.group_daily_chat_summary import (
            GroupDailyChatSummaryRepository,
        )

        saved = await GroupDailyChatSummaryRepository(db_session).get_by_date_and_room(
            record.collect_date,
            record.roomid,
        )
        assert saved is not None
        assert saved.status == "failed"
        assert saved.last_error == "RuntimeError"


class TestProcessDates:
    """process_dates — 批处理结果聚合"""

    async def test_returns_zero_when_no_records(self, db_session: AsyncSession) -> None:
        """无完成记录时返回全零统计"""
        service = GroupDailyChatSummaryService(db_session)
        result = await service.process_dates([date(2026, 7, 29)])
        assert result == {"scanned": 0, "succeeded": 0, "skipped": 0, "failed": 0}

    async def test_processes_single_record_success(self, db_session: AsyncSession) -> None:
        """存在完成记录时进入批处理并按结果聚合"""
        # 构造 ChatRecordDay + CollectionTracker 满足 list_completed_records 条件
        from app.models.collection_tracker import CollectionTracker

        target_date = date(2026, 7, 28)
        record = _make_record([_make_message(msgid="m1")], collect_date=target_date)
        db_session.add(record)
        db_session.add(CollectionTracker(collect_date=target_date, status="success", message_count=1))
        await db_session.commit()

        valid_json = GroupDailyChatSummaryContent(overview="ok")
        mock_llm = MagicMock()
        mock_llm.model_name = "test-model"
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=valid_json.model_dump_json()))
        with patch("app.services.group_daily_chat_summary.get_llm", return_value=mock_llm):
            service = GroupDailyChatSummaryService(db_session)
            result = await service.process_dates([target_date])
        assert result["scanned"] == 1
        assert result["succeeded"] == 1
