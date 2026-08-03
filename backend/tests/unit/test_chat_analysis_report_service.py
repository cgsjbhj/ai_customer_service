#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_service.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告服务的确定性收尾消息过滤测试

from datetime import date
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.chat_analysis_report.schemas import DemandAnalysisResult
from app.services.chat_analysis_report import ChatAnalysisReportService
from utils.logger_setup import logger


Groups = List[Tuple[str, str, List[Dict[str, Any]]]]


def _customer_message(msgid: str, content: str) -> Dict[str, Any]:
    """
    构造客户消息。
    :param msgid: 消息 ID
    :type msgid: str
    :param content: 消息内容
    :type content: str
    :return: 客户消息字典
    :rtype: Dict[str, Any]
    """
    return {"msgid": msgid, "sender_type": 3, "content": content}


class TestDeterministicEndingFilter:
    """验证收尾消息不依赖 LLM 的精确过滤。"""

    def test_exact_ending_message_is_excluded(self) -> None:
        """
        标准化后的精确收尾语应被排除。
        :return: None
        :rtype: None
        """
        groups: Groups = [("room-1", "群一", [_customer_message("m1", " 好的！ ")])]

        assert ChatAnalysisReportService._deterministic_ending_msgids(groups) == {"m1"}

    def test_consultation_containing_ending_phrase_is_not_excluded(self) -> None:
        """
        含收尾词但仍有咨询内容的消息必须保留。
        :return: None
        :rtype: None
        """
        groups: Groups = [("room-1", "群一", [_customer_message("m1", "好的，那退款什么时候到账？")])]

        assert ChatAnalysisReportService._deterministic_ending_msgids(groups) == set()


@pytest.mark.asyncio
async def test_process_slot_skip_llm_keeps_deterministic_exclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    skip_llm 路径仍应过滤精确收尾语，且不得调用任何 LLM 分析。
    :return: None
    :rtype: None
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_owner_userid",
        AsyncMock(return_value={}),
    )
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisReportService(db)
    record = SimpleNamespace(
        roomid="room-1",
        room_name="群一",
        messages_json=[_customer_message("ending", "好的")],
    )
    service._load_group_records = AsyncMock(return_value=[record])
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.aggregate_staff_timeliness = AsyncMock(
        return_value={"coverage": {}, "staffs": [], "unmatched_responders": []}
    )
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(return_value=([], {"excluded_msgids": ["ending"], "excluded_count": 1}))
    service._map_department_names = AsyncMock(return_value={})
    service._classify_message_intents = AsyncMock(side_effect=AssertionError("不得调用 LLM 意图分类"))
    service._analyze_demand = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_sentiment = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_service_quality = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_product_issues = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_risk = AsyncMock(side_effect=AssertionError("不得调用 LLM"))
    service._analyze_segmentation = AsyncMock(side_effect=AssertionError("不得调用 LLM"))

    result = await service.process_slot(date(2026, 8, 1), "day", skip_llm=True, markdown=False)

    assert result == "succeeded"
    assert service._build_events.await_args.args[3] == {"ending"}
    service._classify_message_intents.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_dimension_failure_logs_traceback() -> None:
    """
    LLM 分块失败日志必须包含维度、异常详情和 Loguru traceback。
    :return: None
    :rtype: None
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"
    service._invoke_json = AsyncMock(side_effect=TimeoutError("LLM timed out"))
    captured: List[Dict[str, Any]] = []
    sink_id = logger.add(lambda message: captured.append(message.record), level="WARNING")
    try:
        result = await service._run_dimension(
            [
                (
                    "room-1",
                    "群一",
                    [
                        {
                            **_customer_message("m1", "咨询"),
                            "msgtime": 1,
                            "from_user": "customer",
                        }
                    ],
                )
            ],
            "prompt",
            DemandAnalysisResult,
            "topics",
        )
    finally:
        logger.remove(sink_id)

    assert result == DemandAnalysisResult()
    failure_record = next(record for record in captured if "LLM 分块失败" in record["message"])
    assert "date=2026-08-01" in failure_record["message"]
    assert "slot=day" in failure_record["message"]
    assert "error_type=TimeoutError" in failure_record["message"]
    assert "LLM timed out" in failure_record["message"]
    assert failure_record["exception"].type is TimeoutError
