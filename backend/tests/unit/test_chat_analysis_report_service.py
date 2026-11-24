#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_analysis_report_service.py
# @Author: 万思磊
# @Date: 2026/8/3
# @Desc: 聊天分析报告服务的确定性收尾消息过滤 + map_reduce 文档链测试 + 事件超时判定日报独立配置接入
#        （spec: chat-reply-timeout-metric「日报超时独立配置」「落库快照口径」）

from datetime import date, datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Set, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.chat_analysis_report.prompts import (
    ISSUE_VIEW_BATCH_PROMPT,
    build_customer_view_batch_prompt,
)
from app.agents.chat_analysis_report.schemas import (
    CustomerViewBatchResult,
    DemandAnalysisResult,
    DemandItem,
    DemandQuestion,
    DemandTopic,
    IntentClassificationResult,
    IssueViewBatchResult,
    MessageIntentItem,
    MinutesCommentItem,
    MinutesCommentResult,
    ProductIssue,
    ProductIssuesResult,
    RequirementAnalysisResult,
    RequirementItem,
    ServiceQualityIssue,
    ServiceQualityResult,
)
from app.core.config import settings
from app.repositories.binding_group import ResponderResolution
from app.services.attribution_strategy import AttributionEvent
from app.services.chat_analysis_report import (
    CST,
    SLOT_LABELS,
    TIME_SLOTS,
    ChatAnalysisReportService,
)
from app.services.system_config_service import ReplyTimeoutConfig, ReportTimeoutConfig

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


def _fake_config_service_cls(
    threshold_seconds: int,
    rules: Optional[List[Dict[str, Any]]] = None,
    reminder_threshold_seconds: int = 300,
) -> Any:
    """
    构造假控制中心配置服务工厂（打桩报告侧阈值解析入口, 免真库）。

    日报超时与提醒两套配置独立返回（提醒默认 300, 用于断言互不影响）。

    :param threshold_seconds: 日报超时全局阈值秒
    :type threshold_seconds: int
    :param rules: 日报超时规则集
    :type rules: Optional[List[Dict[str, Any]]]
    :param reminder_threshold_seconds: 提醒全局阈值秒
    :type reminder_threshold_seconds: int
    :return: 可替换 SystemConfigService 的工厂函数
    :rtype: Any
    """

    def _factory(db: Any) -> SimpleNamespace:
        return SimpleNamespace(
            get_report_timeout_config=AsyncMock(
                return_value=ReportTimeoutConfig(threshold_seconds=threshold_seconds, rules=rules or [])
            ),
            get_reply_timeout_config=AsyncMock(
                return_value=ReplyTimeoutConfig(enabled=True, threshold_seconds=reminder_threshold_seconds)
            ),
        )

    return _factory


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
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    _ig_repo_cls = MagicMock()
    _ig_repo_cls.return_value.list_active_with_members = AsyncMock(return_value=[])
    monkeypatch.setattr("app.services.chat_analysis_report.ImplementationGroupRepository", _ig_repo_cls)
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
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(return_value=([], {"excluded_msgids": ["ending"], "excluded_count": 1}))
    service._map_department_names = AsyncMock(return_value={})
    service._classify_message_intents = AsyncMock(side_effect=AssertionError("不得调用 LLM 意图分类"))
    service._analyze_dimensions = AsyncMock(side_effect=AssertionError("不得调用 LLM"))

    result = await service.process_slot(date(2026, 8, 1), "day", skip_llm=True)

    assert result == "succeeded"
    assert service._build_events.await_args.args[3] == {"ending"}
    service._classify_message_intents.assert_not_awaited()
    # 已停用维度（情绪/风险/客户分层）三列对新报告保持 NULL
    report_obj = db.add.call_args[0][0]
    assert report_obj.sentiment_analysis_json is None
    assert report_obj.risk_analysis_json is None
    assert report_obj.customer_segmentation_json is None


@pytest.mark.asyncio
async def test_process_slot_skip_llm_rerun_preserves_llm_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    口径翻新重跑（skip_llm + 既有 succeeded 报告）：
    1. 保留既有四个 LLM 栏目 JSON，不清空；
    2. 复用存量意图排除集（与确定性收尾语过滤合并）；
    3. 指纹按新口径版本重算并写回。
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    _ig_repo_cls = MagicMock()
    _ig_repo_cls.return_value.list_active_with_members = AsyncMock(return_value=[])
    monkeypatch.setattr("app.services.chat_analysis_report.ImplementationGroupRepository", _ig_repo_cls)
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisReportService(db)
    record = SimpleNamespace(
        roomid="room-1",
        room_name="群一",
        messages_json=[_customer_message("ending", "好的")],
    )
    service._load_group_records = AsyncMock(return_value=[record])
    existing = SimpleNamespace(
        status="succeeded",
        source_fingerprint="f" * 64,  # 旧口径指纹 → 版本升级后必然失配 → 重算
        retry_count=0,
        intent_classification_json={"excluded_msgids": ["llm_noise"], "excluded_count": 1},
        requirement_analysis_json={"groups": [{"name": "既有需求组"}]},
        demand_analysis_json={"topics": [], "demands": [], "top_questions": []},
        product_issues_json={"items": [{"x": 1}]},
        service_quality_json={"resolution_rate": 0.9},
        minutes_json={"stats": {"impl_count": 1}, "groups": [{"group_name": "既有纪要组"}]},
        overview_json=None,
        staff_snapshot_json=None,
        group_reply_stats_json=None,
        customer_volume_json=None,
        unbound_rooms_json=None,
        behavior_analysis_json=None,
        model_name=None,
    )
    service.repository.get_by_date_and_slot = AsyncMock(return_value=existing)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(return_value=([], {"excluded_msgids": [], "excluded_count": 0}))
    service._map_department_names = AsyncMock(return_value={})

    result = await service.process_slot(date(2026, 8, 1), "day", skip_llm=True)

    assert result == "succeeded"
    # 意图排除集 = 确定性收尾语 ∪ 存量 LLM 排除
    assert service._build_events.await_args.args[3] == {"ending", "llm_noise"}
    # 四个 LLM 栏目原样保留
    assert existing.requirement_analysis_json == {"groups": [{"name": "既有需求组"}]}
    assert existing.product_issues_json == {"items": [{"x": 1}]}
    assert existing.service_quality_json == {"resolution_rate": 0.9}
    assert existing.demand_analysis_json == {"topics": [], "demands": [], "top_questions": []}
    # 纪要点评（含 LLM 产物）与 LLM 栏目同语义保留
    assert existing.minutes_json == {"stats": {"impl_count": 1}, "groups": [{"group_name": "既有纪要组"}]}
    # 指纹按新口径版本重算写回（与旧值不同）
    assert existing.source_fingerprint != "f" * 64
    assert existing.status == "succeeded"


# ─ _classify_message_intents 多块合并 ─────────────────────────────


@pytest.mark.asyncio
async def test_classify_message_intents_merges_items_across_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    意图分类在多块场景下应合并 items，正确过滤 ack/noise。
    """
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"

    groups: Groups = [
        (
            "room-1",
            "群一",
            [
                {
                    "msgid": "m1",
                    "sender_type": 3,
                    "content": "好的",
                    "msgtime": 1,
                    "from_user": "c",
                }
            ],
        ),
        (
            "room-2",
            "群二",
            [
                {
                    "msgid": "m2",
                    "sender_type": 3,
                    "content": "哦",
                    "msgtime": 2,
                    "from_user": "c",
                }
            ],
        ),
    ]

    async def fake_map_invoke(
        prompt,
        model,
        chunks_text,
        dimension_label,
        report_date=None,
        time_slot=None,
        usage_tracker=None,
    ):  # type: ignore[no-untyped-def]
        assert dimension_label == "IntentClassificationResult"
        return [
            IntentClassificationResult(items=[MessageIntentItem(msgid="m1", intent="acknowledgment")]),
            IntentClassificationResult(items=[MessageIntentItem(msgid="m2", intent="noise")]),
        ]

    monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
    service._pack_customer_messages_for_intent = MagicMock(return_value=(["chunk-m1", "chunk-m2"], {"m1", "m2"}))

    excluded = await service._classify_message_intents(groups)
    assert excluded == {"m1", "m2"}


# ─ 证据反查来源群/客户（诉求/产品问题）──────────────────────────────


class TestResolveSourceFromEvidence:
    """验证 _resolve_source_from_evidence 从证据消息反查来源（不信任 LLM 预填值）。"""

    @staticmethod
    def _service() -> ChatAnalysisReportService:
        return ChatAnalysisReportService(AsyncMock())

    def test_picks_first_customer_evidence(self) -> None:
        """取第一条 sender_type=3 证据消息的群与发送客户。"""
        groups: Groups = [
            (
                "room-1",
                "VIP群",
                [
                    {
                        "msgid": "m1",
                        "sender_type": 2,
                        "content": "客服回复",
                        "from_user": "staff_a",
                    },
                    {
                        "msgid": "m2",
                        "sender_type": 3,
                        "content": "客户提问",
                        "from_user": "c1",
                    },
                    {
                        "msgid": "m3",
                        "sender_type": 3,
                        "content": "再问",
                        "from_user": "c2",
                    },
                ],
            )
        ]
        item = SimpleNamespace(
            evidence_message_ids=["m1", "m2", "m3"],
            roomid="LLM_GARBAGE",
            room_name="x",
            customer_wx_user_id="LLM_GARBAGE",
            customer_name="x",
        )
        self._service()._resolve_source_from_evidence([item], groups)
        assert item.roomid == "room-1"
        assert item.customer_wx_user_id == "c1"
        # 名称字段被清空，统一交给 _backfill_source_names
        assert item.room_name is None
        assert item.customer_name is None

    def test_no_customer_evidence_blanks_source(self) -> None:
        """证据无客户消息时来源字段置空。"""
        groups: Groups = [("room-1", "群一", [{"msgid": "m1", "sender_type": 2, "from_user": "s"}])]
        item = SimpleNamespace(
            evidence_message_ids=["m1"],
            roomid=None,
            room_name=None,
            customer_wx_user_id=None,
            customer_name=None,
        )
        self._service()._resolve_source_from_evidence([item], groups)
        assert item.roomid is None
        assert item.customer_wx_user_id is None


@pytest.mark.asyncio
async def test_backfill_source_names_uses_repo_lookups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_backfill_source_names 用 RoomRepository / WecomExternalUserRepository 补齐名称。"""
    service = ChatAnalysisReportService(AsyncMock())
    items = [
        SimpleNamespace(roomid="r1", room_name=None, customer_wx_user_id="c1", customer_name=None),
        SimpleNamespace(roomid="r2", room_name=None, customer_wx_user_id="c2", customer_name=None),
    ]

    room_repo = MagicMock()
    room_repo.map_roomid_to_room_name = AsyncMock(return_value={"r1": "VIP群"})
    wecom_repo = MagicMock()
    wecom_repo.batch_get_by_wx_user_ids = AsyncMock(return_value={"c1": SimpleNamespace(name="张三")})
    monkeypatch.setattr("app.services.chat_analysis_report.RoomRepository", lambda _db: room_repo)
    monkeypatch.setattr(
        "app.services.chat_analysis_report.WecomExternalUserRepository",
        lambda _db: wecom_repo,
    )

    await service._backfill_source_names(items)
    assert items[0].room_name == "VIP群"
    assert items[0].customer_name == "张三"
    # 查不到的保持 None
    assert items[1].room_name is None
    assert items[1].customer_name is None


# ─ 绑定组配对口径（数据驱动）────────────────────────────────────


@pytest.mark.asyncio
async def test_map_roomid_to_bound_responders_delegates_to_room_bindings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """默认（unified）口径由统一绑定仓储数据驱动，无时段维度。"""
    from app.repositories.binding_group import ResponderResolution
    from app.services import room_service as rs

    captured: dict = {}

    async def fake_resolve(self: object, roomids: list) -> dict:
        captured["roomids"] = list(roomids)
        return {
            "r_exclusive": ResponderResolution(
                responder_wx_user_ids={"wx_a"},
                mode="exclusive",
                responder_staff_ids={1},
            ),
            "r_shared": ResponderResolution(
                responder_wx_user_ids={"wx_b", "wx_c"},
                mode="shared",
                responder_staff_ids={2, 3},
            ),
        }

    monkeypatch.setattr(rs.RoomBindingRepository, "resolve_responders", fake_resolve)
    monkeypatch.setattr(rs.settings, "BINDING_SOURCE", "unified")

    pairs = [
        ("r_exclusive", "普通群"),
        ("r_shared", "【央厨】值班群"),
        ("r_unbound", "无绑定群"),
    ]
    result = await rs.map_roomid_to_bound_responders(AsyncMock(), pairs, "day")

    # 透传 roomids（保序）；unified 源不区分 time_slot
    assert captured["roomids"] == ["r_exclusive", "r_shared", "r_unbound"]
    assert result["r_exclusive"].responder_wx_user_ids == {"wx_a"}
    assert result["r_exclusive"].mode == "exclusive"
    assert result["r_shared"].mode == "shared"
    assert "r_unbound" not in result


async def test_map_roomid_to_bound_responders_legacy_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BINDING_SOURCE=legacy 回退绑定组三表口径（回滚对账用），带时段过滤。"""
    from app.repositories.binding_group import ResponderResolution
    from app.services import room_service as rs

    captured: dict = {}

    async def fake_resolve(self: object, roomids: list, time_slot: str) -> dict:
        captured["roomids"] = list(roomids)
        captured["time_slot"] = time_slot
        return {"r_exclusive": ResponderResolution({"wx_a"}, "exclusive", {1})}

    monkeypatch.setattr(rs.BindingGroupRepository, "resolve_responders", fake_resolve)
    monkeypatch.setattr(rs.settings, "BINDING_SOURCE", "legacy")

    result = await rs.map_roomid_to_bound_responders(AsyncMock(), [("r_exclusive", "群")], "evening")

    assert captured["roomids"] == ["r_exclusive"]
    assert captured["time_slot"] == "evening"
    assert result["r_exclusive"].responder_wx_user_ids == {"wx_a"}


# ─ 超时会话 Excel 导出 ────────────────────────────────────────────


def test_build_timeout_xlsx_roundtrip() -> None:
    """build_timeout_xlsx 输出可被 openpyxl 解析，表头/格式化正确。"""
    import base64
    from io import BytesIO

    from openpyxl import load_workbook

    from app.services.chat_analysis_export import build_timeout_xlsx

    events = [
        SimpleNamespace(
            room_name="VIP群",
            roomid="r1",
            customer_name="张三",
            customer_wx_user_id="c1",
            question_content="什么时候发货\n换行",
            question_msgtime=1722873600000,  # 2024-08-06 00:00 CST
            responder_type=2,
            staff_name="李四",
            reply_duration_seconds=975,
            bucket="over_30",
            is_timeout=True,
        ),
        SimpleNamespace(
            room_name=None,
            roomid="r2",
            customer_name=None,
            customer_wx_user_id="c2",
            question_content=None,
            question_msgtime=None,
            responder_type=1,
            staff_name=None,
            reply_duration_seconds=None,
            bucket="unanswered",
            is_timeout=None,
        ),
    ]
    xlsx_bytes = build_timeout_xlsx(events)
    # base64 编解码往返
    decoded = base64.b64decode(base64.b64encode(xlsx_bytes).decode("ascii"))
    wb = load_workbook(BytesIO(decoded))
    sheet = wb.active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == (
        "群名",
        "客户",
        "问题",
        "提问时间",
        "回复人",
        "等待时长",
        "是否超时",
    )
    assert rows[1][0] == "VIP群"
    assert rows[1][2] == "什么时候发货 换行"  # 换行被压扁
    assert rows[1][3] == "08-06 00:00:00"
    assert rows[1][4] == "李四"
    assert rows[1][5] == "17分钟"  # 975s 分钟粒度向上取整
    assert rows[1][6] == "是"
    # 机器人 + 未回复
    assert rows[2][0] == "r2"
    assert rows[2][3] == "-"
    assert rows[2][4] == "机器人"
    assert rows[2][5] == "未回复"
    assert rows[2][6] == "未回复"


def test_build_timeout_xlsx_empty_only_header() -> None:
    """空数据仅输出表头一行。"""
    from io import BytesIO

    from openpyxl import load_workbook

    from app.services.chat_analysis_export import build_timeout_xlsx

    wb = load_workbook(BytesIO(build_timeout_xlsx([])))
    rows = list(wb.active.iter_rows(values_only=True))
    assert len(rows) == 1
    assert rows[0][0] == "群名"


# ─ 员工时效：reply_count 求和 + message_count 时段窗口 ──────────────


class TestMinutesComputeAndComment:
    """纪要组装与五段点评（spec: report-minutes）：入栏/非成员忽略/重复合并/点评降级/day 槽承载与配对排除。"""

    BASE = 1_780_000_000_000

    @staticmethod
    def _groups() -> List[Tuple[str, str, List[Dict[str, Any]]]]:
        return [
            (
                "wr_1",
                "实施服务群",
                [
                    {
                        "msgid": "min1",
                        "sender_type": 2,
                        "from_user": "wx_member",
                        "from_user_name": "孟然",
                        "msgtime": TestMinutesComputeAndComment.BASE,
                        "content": "【##实施纪要##】一、基本信息\n客户名：太原嘉多悦",
                    },
                    {
                        "msgid": "min2",
                        "sender_type": 2,
                        "from_user": "wx_member",
                        "from_user_name": "孟然",
                        "msgtime": TestMinutesComputeAndComment.BASE + 1000,
                        "content": "【##回访纪要##】一、基本信息\n客户名：海南鸿骏",
                    },
                    {
                        "msgid": "min3",
                        "sender_type": 2,
                        "from_user": "wx_member",
                        "from_user_name": "孟然",
                        "msgtime": TestMinutesComputeAndComment.BASE + 2000,
                        "content": "【##实施纪要##】一、基本信息\n客户名：太原嘉多悦",  # 同人同内容重复
                    },
                    {
                        "msgid": "min_out",
                        "sender_type": 2,
                        "from_user": "wx_outsider",
                        "from_user_name": "路人",
                        "msgtime": TestMinutesComputeAndComment.BASE + 3000,
                        "content": "【##实施纪要##】一、基本信息\n客户名：X",
                    },
                    {
                        "msgid": "q1",
                        "sender_type": 3,
                        "from_user": "ext_c",
                        "msgtime": TestMinutesComputeAndComment.BASE - 500_000,
                        "content": "什么时候发货",
                    },
                ],
            )
        ]

    @staticmethod
    def _mock_member_layers(monkeypatch: pytest.MonkeyPatch) -> None:
        """mock 实施组与员工主数据（成员=wx_member）。"""
        ig_repo_cls = MagicMock()
        ig_repo_cls.return_value.list_active_with_members = AsyncMock(
            return_value=[
                (
                    SimpleNamespace(id=1, name="实施一组"),
                    [SimpleNamespace(id=9, name="孟然", wx_user_id="wx_member", department_id=None)],
                )
            ]
        )
        staff_repo_cls = MagicMock()
        staff_repo_cls.return_value.map_active_by_wx_user_ids = AsyncMock(
            return_value={"wx_member": SimpleNamespace(id=9, name="孟然", department_id=None)}
        )
        monkeypatch.setattr("app.services.chat_analysis_report.ImplementationGroupRepository", ig_repo_cls)
        monkeypatch.setattr("app.services.chat_analysis_report.StaffRepository", staff_repo_cls)

    @pytest.mark.asyncio
    async def test_compute_minutes_payload_and_comment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """入栏与点评：成员条目入栏（重复合并计 1）、非成员忽略、五段点评挂条目、零提交统计含未交成员。"""
        self._mock_member_layers(monkeypatch)
        comment = MinutesCommentItem(
            msgid="min1",
            problem_solution="复秤数据需人工转录",
            today_work="初始化培训与全流程演练",
            boss_view="老板关注减员增效",
            anomaly="无",
            tip="跟进数据清理",
        )
        map_invoke_mock = AsyncMock(return_value=[MinutesCommentResult(items=[comment])])
        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", map_invoke_mock)

        service = ChatAnalysisReportService(AsyncMock())
        service._report_date = date(2026, 11, 4)
        service._time_slot = "day"
        service._usage_tracker = SimpleNamespace()
        payload, msgids = await service._compute_minutes(self._groups(), skip_llm=False)

        items = payload["groups"][0]["members"][0]["items"]  # type: ignore[index]
        assert [i["type"] for i in items] == ["implementation", "visit"]
        assert items[0]["dedup"] is True  # min1/min3 合并计 1 并标注
        assert items[0]["comment"]["boss_view"] == "老板关注减员增效"
        assert items[1]["comment"] is None  # 无点评结果的条目为 None
        assert msgids == {"min1", "min2"}  # 非成员 min_out 不在排除集
        stats = payload["stats"]  # type: ignore[index]
        assert stats["impl_count"] == 1 and stats["visit_count"] == 1 and stats["member_count"] == 1
        # 全组仅 1 名成员且已提交 → 零提交为空
        assert stats["zero_submission_members"] == []

    @pytest.mark.asyncio
    async def test_comment_failure_degrades(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """点评批量调用异常：条目照常产出（comment=None）、不抛异常。"""
        self._mock_member_layers(monkeypatch)
        monkeypatch.setattr(
            "app.services.chat_analysis_report.map_invoke",
            AsyncMock(side_effect=RuntimeError("llm down")),
        )
        service = ChatAnalysisReportService(AsyncMock())
        service._report_date = date(2026, 11, 4)
        service._time_slot = "day"
        service._usage_tracker = SimpleNamespace()
        payload, _ = await service._compute_minutes(self._groups(), skip_llm=False)

        items = payload["groups"][0]["members"][0]["items"]  # type: ignore[index]
        assert all(i["comment"] is None for i in items)

    @pytest.mark.asyncio
    async def test_no_groups_configured_returns_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """未配置实施组：无 payload、无排除 msgid。"""
        ig_repo_cls = MagicMock()
        ig_repo_cls.return_value.list_active_with_members = AsyncMock(return_value=[])
        monkeypatch.setattr("app.services.chat_analysis_report.ImplementationGroupRepository", ig_repo_cls)

        service = ChatAnalysisReportService(AsyncMock())
        payload, msgids = await service._compute_minutes(self._groups(), skip_llm=False)
        assert payload is None and msgids == set()

    @pytest.mark.asyncio
    async def test_process_slot_day_carries_minutes_and_excludes_from_pairing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """day 槽：minutes_json 写入且纪要 msgid 并入配对排除集；skip_llm 不触点评调用。"""
        monkeypatch.setattr(
            "app.services.chat_analysis_report.get_llm",
            lambda: SimpleNamespace(model_name="test-model"),
        )
        monkeypatch.setattr(
            "app.services.chat_analysis_report.map_roomid_to_bound_responders",
            AsyncMock(return_value={}),
        )
        self._mock_member_layers(monkeypatch)
        map_invoke_mock = AsyncMock(side_effect=AssertionError("skip_llm 不应触发点评调用"))
        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", map_invoke_mock)

        db = AsyncMock()
        db.add = MagicMock()
        service = ChatAnalysisReportService(db)
        record = SimpleNamespace(roomid="wr_1", room_name="实施服务群", messages_json=self._groups()[0][2])
        service._load_group_records = AsyncMock(return_value=[record])
        service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
        service.repository.replace_events = AsyncMock()
        service.repository.aggregate_overview = AsyncMock(return_value={})
        service.repository.list_slot_events = AsyncMock(return_value=[])
        service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
        service._build_events = AsyncMock(return_value=([], {"excluded_msgids": [], "excluded_count": 0}))
        service._map_department_names = AsyncMock(return_value={})
        service._classify_message_intents = AsyncMock(side_effect=AssertionError("skip_llm 不应调意图分类"))

        result = await service.process_slot(date(2026, 11, 4), "day", skip_llm=True)

        assert result == "succeeded"
        assert {"min1", "min2"} <= service._build_events.await_args.args[3]  # 纪要并入配对排除集
        report_obj = db.add.call_args[0][0]
        assert report_obj.minutes_json is not None
        assert report_obj.minutes_json["groups"][0]["group_name"] == "实施一组"
        map_invoke_mock.assert_not_awaited()


class TestBuildEventsSubstituteExclusion:
    """_build_events 替回剔除（spec: timeout-any-staff-reply）。

    任一员工回复即结束等待；绑定群内非绑定员工替回的回合整体剔除（不落事件、不归因任何人）；
    绑定人回复与机器人回复照旧；未绑定群不剔除（维持现状）。
    """

    @staticmethod
    def _groups() -> List[Tuple[str, str, List[Dict[str, Any]]]]:
        base = 1_700_000_000_000
        return [
            (
                "room-bound",
                "绑定群-替回",
                [
                    {"msgid": "q1", "sender_type": 3, "from_user": "wx_c1", "msgtime": base, "content": "q1"},
                    {
                        "msgid": "s_sub",
                        "sender_type": 2,
                        "from_user": "wx_sub",
                        "msgtime": base + 600_000,
                        "content": "替回",
                    },
                ],
            ),
            (
                "room-bound2",
                "绑定群-本人回",
                [
                    {"msgid": "q2", "sender_type": 3, "from_user": "wx_c2", "msgtime": base, "content": "q2"},
                    {
                        "msgid": "s_owner",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": base + 600_000,
                        "content": "本人回",
                    },
                ],
            ),
            (
                "room-robot",
                "绑定群-机器人回",
                [
                    {"msgid": "q3", "sender_type": 3, "from_user": "wx_c3", "msgtime": base, "content": "q3"},
                    {
                        "msgid": "s_bot",
                        "sender_type": 1,
                        "from_user": "wx_bot",
                        "msgtime": base + 600_000,
                        "content": "bot",
                    },
                ],
            ),
            (
                "room-unbound",
                "未绑定群",
                [
                    {"msgid": "q4", "sender_type": 3, "from_user": "wx_c4", "msgtime": base, "content": "q4"},
                    {
                        "msgid": "s_any",
                        "sender_type": 2,
                        "from_user": "wx_sub",
                        "msgtime": base + 600_000,
                        "content": "任意员工",
                    },
                ],
            ),
        ]

    @pytest.mark.asyncio
    async def test_substitute_turn_excluded_and_others_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """替回回合剔除；绑定人/机器人照旧落事件；未绑定群替回不剔除。"""
        service = ChatAnalysisReportService(AsyncMock())
        staff_map = {
            "wx_a": SimpleNamespace(id=1, name="A", department_id=None),
            "wx_sub": SimpleNamespace(id=9, name="替回人", department_id=None),
        }
        staff_repo_cls = MagicMock()
        staff_repo_cls.return_value.map_active_by_wx_user_ids = AsyncMock(return_value=staff_map)
        ext_repo_cls = MagicMock()
        ext_repo_cls.return_value.batch_get_by_wx_user_ids = AsyncMock(return_value={})
        monkeypatch.setattr("app.services.chat_analysis_report.StaffRepository", staff_repo_cls)
        monkeypatch.setattr("app.services.chat_analysis_report.WecomExternalUserRepository", ext_repo_cls)
        monkeypatch.setattr(
            "app.services.chat_analysis_report.SystemConfigService",
            _fake_config_service_cls(900),
        )

        bindings_map = {
            "room-bound": ResponderResolution(
                responder_wx_user_ids={"wx_a"}, mode="exclusive", responder_staff_ids={1}
            ),
            "room-bound2": ResponderResolution(
                responder_wx_user_ids={"wx_a"}, mode="exclusive", responder_staff_ids={1}
            ),
            "room-robot": ResponderResolution(
                responder_wx_user_ids={"wx_a"}, mode="exclusive", responder_staff_ids={1}
            ),
        }
        events, _ = await service._build_events(
            date(2026, 8, 1), "day", self._groups(), set(), None, None, bindings_map
        )
        by_room = {e.roomid: e for e in events}
        assert "room-bound" not in by_room  # 替回回合整体剔除，不产生任何指标
        assert set(by_room) == {"room-bound2", "room-robot", "room-unbound"}
        assert by_room["room-bound2"].staff_id == 1  # 绑定人照旧归因实际回复人
        assert by_room["room-robot"].responder_type == 1  # 机器人回复照旧有效
        assert by_room["room-unbound"].responder_wx_user_id == "wx_sub"  # 未绑定群维持现状


class TestBuildEventsTimeoutFromReportConfig:
    """_build_events 超时判定接入日报超时独立配置（spec: chat-reply-timeout-metric）。

    全局阈值 + 分人分档规则来自 report_timeout.* 独立配置（与提醒配置互不影响：
    提醒的 10 分钟只是催办, 不代表 10 分钟即超时）；is_timeout 落库为当时生效口径的快照。
    """

    BASE = 1_700_000_000_000

    @classmethod
    def _reply_group(cls, roomid: str, staff_wx: str, duration_ms: int) -> Tuple[str, str, List[Dict[str, Any]]]:
        """
        构造单群「客户问题 + 员工回复」消息组。

        :param roomid: 群 ID
        :type roomid: str
        :param staff_wx: 回复员工 wx
        :type staff_wx: str
        :param duration_ms: 回复等待毫秒数
        :type duration_ms: int
        :return: 群消息组
        :rtype: Tuple[str, str, List[Dict[str, Any]]]
        """
        return (
            roomid,
            f"群-{roomid}",
            [
                {
                    "msgid": "q1",
                    "sender_type": 3,
                    "from_user": "wx_c1",
                    "msgtime": cls.BASE,
                    "content": "问题",
                },
                {
                    "msgid": "s1",
                    "sender_type": 2,
                    "from_user": staff_wx,
                    "msgtime": cls.BASE + duration_ms,
                    "content": "回复",
                },
            ],
        )

    async def _build_with_config(
        self,
        monkeypatch: pytest.MonkeyPatch,
        threshold_seconds: int,
        duration_ms: int,
        staff_wx: str,
        bound: Optional[Set[str]],
        rules: Optional[List[Dict[str, Any]]] = None,
        reminder_threshold_seconds: int = 300,
    ) -> List[Any]:
        """
        以指定日报超时配置跑 _build_events（打桩配置服务与人员仓储, 免真库）。

        :param monkeypatch: pytest monkeypatch
        :type monkeypatch: pytest.MonkeyPatch
        :param threshold_seconds: 日报超时全局阈值秒
        :type threshold_seconds: int
        :param duration_ms: 回复等待毫秒数
        :type duration_ms: int
        :param staff_wx: 实际回复员工 wx
        :type staff_wx: str
        :param bound: 群绑定负责人集合（None=未绑定群）
        :type bound: Optional[Set[str]]
        :param rules: 日报超时规则集
        :type rules: Optional[List[Dict[str, Any]]]
        :param reminder_threshold_seconds: 提醒全局阈值秒（断言互不影响用）
        :type reminder_threshold_seconds: int
        :return: 事件列表
        :rtype: List[Any]
        """
        monkeypatch.setattr(
            "app.services.chat_analysis_report.SystemConfigService",
            _fake_config_service_cls(threshold_seconds, rules, reminder_threshold_seconds),
        )
        staff_map = {staff_wx: SimpleNamespace(id=1, name="S", department_id=None)}
        staff_repo_cls = MagicMock()
        staff_repo_cls.return_value.map_active_by_wx_user_ids = AsyncMock(return_value=staff_map)
        ext_repo_cls = MagicMock()
        ext_repo_cls.return_value.batch_get_by_wx_user_ids = AsyncMock(return_value={})
        monkeypatch.setattr("app.services.chat_analysis_report.StaffRepository", staff_repo_cls)
        monkeypatch.setattr("app.services.chat_analysis_report.WecomExternalUserRepository", ext_repo_cls)
        service = ChatAnalysisReportService(AsyncMock())
        groups = [self._reply_group("room-1", staff_wx, duration_ms)]
        bindings_map = None
        if bound is not None:
            bindings_map = {
                "room-1": ResponderResolution(
                    responder_wx_user_ids=bound,
                    mode=("exclusive" if len(bound) == 1 else "shared"),
                    responder_staff_ids={1},
                )
            }
        events, _ = await service._build_events(date(2026, 11, 18), "day", groups, set(), None, None, bindings_map)
        return events

    @pytest.mark.asyncio
    async def test_report_threshold_drives_is_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """日报超时全局阈值→事件 is_timeout 跟随：900 时 400s 不超时, 300 时超时。"""
        strict = await self._build_with_config(monkeypatch, 300, 400_000, "wx_a", {"wx_a"})
        assert strict[0].is_timeout is True
        default = await self._build_with_config(monkeypatch, 900, 400_000, "wx_a", {"wx_a"})
        assert default[0].is_timeout is False

    @pytest.mark.asyncio
    async def test_tier_rule_follows_responder(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """分档规则按实际回复人生效：wx_a 300 档 400s 超时, wx_b 默认 900 档 400s 不超时。"""
        rules = [{"name": "A档-5分钟", "staff_wx_ids": ["wx_a"], "threshold_seconds": 300}]
        events_a = await self._build_with_config(monkeypatch, 900, 400_000, "wx_a", {"wx_a", "wx_b"}, rules=rules)
        events_b = await self._build_with_config(monkeypatch, 900, 400_000, "wx_b", {"wx_a", "wx_b"}, rules=rules)
        assert events_a[0].is_timeout is True
        assert events_b[0].is_timeout is False

    @pytest.mark.asyncio
    async def test_reminder_threshold_does_not_affect_report(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """两套配置互不影响：提醒阈值 300（会催办）, 日报超时阈值 900, 400s 事件日报不算超时。"""
        events = await self._build_with_config(
            monkeypatch, 900, 400_000, "wx_a", {"wx_a"}, reminder_threshold_seconds=300
        )
        assert events[0].is_timeout is False

    @pytest.mark.asyncio
    async def test_config_change_keeps_snapshot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """落库快照：日报超时配置改阈值后, 已生成事件的 is_timeout 不重算, 新事件按新口径。"""
        first = await self._build_with_config(monkeypatch, 900, 400_000, "wx_a", {"wx_a"})
        assert first[0].is_timeout is False
        second = await self._build_with_config(monkeypatch, 300, 400_000, "wx_a", {"wx_a"})
        assert second[0].is_timeout is True
        assert first[0].is_timeout is False


class TestStaffTimelinessCounts:
    """验证 reply_count（repo 内求和）与 _compute_staff_message_counts（时段窗口）。"""

    def test_compute_staff_message_counts_slot_window(self) -> None:
        """sender_type=2 且 msgtime 落在 [slot_start_ms, slot_end_ms) 内才计入。"""
        # 窗口 09:00-18:30 CST = [1722873600000-ish]; 用简单整数 ms 控制
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    {
                        "msgid": "a",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 100,
                    },
                    {
                        "msgid": "b",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 150,
                    },
                    {
                        "msgid": "c",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 300,
                    },  # 窗口外
                    {
                        "msgid": "d",
                        "sender_type": 3,
                        "from_user": "wx_c",
                        "msgtime": 120,
                    },  # 非员工
                    {
                        "msgid": "e",
                        "sender_type": 2,
                        "from_user": "wx_b",
                        "msgtime": 180,
                    },
                ],
            )
        ]
        counts = ChatAnalysisReportService._compute_staff_message_counts(groups, 100, 200)
        assert counts == {"wx_a": 2, "wx_b": 1}

    def test_compute_staff_message_counts_missing_uid_skipped(self) -> None:
        """from_user 缺失的员工消息跳过。"""
        groups: Groups = [
            (
                "room-1",
                "群一",
                [{"msgid": "x", "sender_type": 2, "from_user": "", "msgtime": 100}],
            )
        ]
        assert ChatAnalysisReportService._compute_staff_message_counts(groups, 0, 1000) == {}

    def test_compute_bound_staff_message_counts_only_bound_rooms_and_members(
        self,
    ) -> None:
        """绑定群口径：仅统计员工在其绑定群内的消息；未绑定群与非绑定成员不计入。"""
        groups: Groups = [
            (
                "room-bound",
                "绑定群",
                [
                    {
                        "msgid": "a",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 100,
                    },
                    {
                        "msgid": "b",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 150,
                    },
                    {
                        "msgid": "c",
                        "sender_type": 2,
                        "from_user": "wx_outsider",
                        "msgtime": 120,
                    },
                    {
                        "msgid": "d",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 300,
                    },  # 窗口外
                ],
            ),
            (
                "room-unbound",
                "未绑定群",
                [
                    {
                        "msgid": "e",
                        "sender_type": 2,
                        "from_user": "wx_a",
                        "msgtime": 110,
                    },
                ],
            ),
        ]
        bindings_map = {
            "room-bound": ResponderResolution(
                responder_wx_user_ids={"wx_a", "wx_b"},
                mode="shared",
                responder_staff_ids={1, 2},
            )
        }
        counts = ChatAnalysisReportService._compute_bound_staff_message_counts(groups, bindings_map, 100, 200)
        assert counts == {"wx_a": 2}

    def test_compute_bound_staff_message_counts_no_bindings(self) -> None:
        """bindings_map 为空 / 群未命中解析结果时全部为零。"""
        groups: Groups = [
            (
                "room-1",
                "群一",
                [{"msgid": "a", "sender_type": 2, "from_user": "wx_a", "msgtime": 100}],
            )
        ]
        assert ChatAnalysisReportService._compute_bound_staff_message_counts(groups, None, 0, 1000) == {}
        assert ChatAnalysisReportService._compute_bound_staff_message_counts(groups, {}, 0, 1000) == {}

    def test_compute_staff_message_counts_includes_boundary_reply_msgids(self) -> None:
        """跨窗边界回复：msgid 命中 extra_reply_msgids 时即使 msgtime 在窗口外也计入。"""
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    {"msgid": "q", "sender_type": 3, "from_user": "wx_c", "msgtime": 180},
                    # 跨窗回复：msgtime=300 在窗口 [100,200) 外，但作为本时段事件的回复消息
                    {"msgid": "reply-x", "sender_type": 2, "from_user": "wx_a", "msgtime": 300},
                    # 窗口外且不在回复集合 → 不计
                    {"msgid": "other", "sender_type": 2, "from_user": "wx_a", "msgtime": 400},
                ],
            )
        ]
        counts = ChatAnalysisReportService._compute_staff_message_counts(
            groups, 100, 200, extra_reply_msgids={"reply-x"}
        )
        assert counts == {"wx_a": 1}

    def test_compute_bound_staff_message_counts_includes_boundary_reply_msgids(self) -> None:
        """绑定口径：跨窗边界回复（绑定成员在绑定群）经 extra_reply_msgids 计入。"""
        groups: Groups = [
            (
                "room-bound",
                "绑定群",
                [
                    {"msgid": "q", "sender_type": 3, "from_user": "wx_c", "msgtime": 180},
                    # 张志高场景：18:2x 提问（窗口内），52 分后回复落在窗口外
                    {"msgid": "reply-zzg", "sender_type": 2, "from_user": "wx_zzg", "msgtime": 3340000},
                    {"msgid": "noise", "sender_type": 2, "from_user": "wx_zzg", "msgtime": 3340001},
                ],
            )
        ]
        bindings_map = {
            "room-bound": ResponderResolution(
                responder_wx_user_ids={"wx_zzg"},
                mode="exclusive",
                responder_staff_ids={7},
            )
        }
        counts = ChatAnalysisReportService._compute_bound_staff_message_counts(
            groups, bindings_map, 100, 200, extra_reply_msgids={"reply-zzg"}
        )
        assert counts == {"wx_zzg": 1}


@pytest.mark.asyncio
async def test_process_slot_passes_reply_msgids_to_message_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    process_slot 应把本时段事件的 reply_msgid 集合传入两个消息计数函数
    （跨窗边界回复计入发送消息量的接线验证）。
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisReportService(db)
    record = SimpleNamespace(roomid="room-1", room_name="群一", messages_json=[])
    service._load_group_records = AsyncMock(return_value=[record])
    service._collect_minutes_entries = AsyncMock(return_value=([], []))
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    # _build_events 返回两条已回复事件（reply_msgid 非空）+ 一条未回复
    service._build_events = AsyncMock(
        return_value=(
            [
                SimpleNamespace(reply_msgid="m-r1"),
                SimpleNamespace(reply_msgid="m-r2"),
                SimpleNamespace(reply_msgid=None),
            ],
            {"excluded_msgids": [], "excluded_count": 0},
        )
    )
    service._map_department_names = AsyncMock(return_value={})
    staff_counter = MagicMock(return_value={})
    bound_counter = MagicMock(return_value={})
    service._compute_staff_message_counts = staff_counter  # type: ignore[method-assign]
    service._compute_bound_staff_message_counts = bound_counter  # type: ignore[method-assign]

    result = await service.process_slot(date(2026, 8, 30), "day", skip_llm=True)

    assert result == "succeeded"
    expected_ids = {"m-r1", "m-r2"}
    assert staff_counter.call_args.kwargs.get("extra_reply_msgids") == expected_ids
    assert bound_counter.call_args.kwargs.get("extra_reply_msgids") == expected_ids


@pytest.mark.asyncio
async def test_process_slot_writes_unbound_rooms_governance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    报告落库「未绑定活跃群清单」（绑定覆盖率治理）：
    有消息但 bindings_map 未命中的群进入清单（按消息数降序），已绑定群不进；全绑定时清单为空。
    """
    from app.models.chat_analysis_report import ChatAnalysisReport as _ReportModel

    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(
            return_value={
                "room-bound": ResponderResolution(
                    responder_wx_user_ids={"wx_a"},
                    mode="exclusive",
                    responder_staff_ids={1},
                )
            }
        ),
    )
    db = AsyncMock()
    db.add = MagicMock()
    service = ChatAnalysisReportService(db)

    def _record(roomid: str, room_name: str, count: int) -> SimpleNamespace:
        return SimpleNamespace(
            roomid=roomid,
            room_name=room_name,
            messages_json=[
                {
                    "msgid": f"{roomid}-{i}",
                    "sender_type": 3,
                    "from_user": "wx_c",
                    "msgtime": 100 + i,
                    "content": f"问题{i}",  # 内容各异，避免触发连续重复爆发去重
                }
                for i in range(count)
            ],
        )

    service._load_group_records = AsyncMock(
        return_value=[
            _record("room-bound", "已绑定群", 1),
            _record("room-unbound", "未绑定群A", 2),
            _record("room-unbound-2", "未绑定群B", 5),
        ]
    )
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(return_value=([], {"excluded_msgids": [], "excluded_count": 0}))
    service._map_department_names = AsyncMock(return_value={})
    service._collect_minutes_entries = AsyncMock(return_value=([], []))

    result = await service.process_slot(date(2026, 8, 30), "day", skip_llm=True)

    assert result == "succeeded"
    added_reports = [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], _ReportModel)]
    assert added_reports, "应创建并 add 报告行"
    items = added_reports[0].unbound_rooms_json["items"]
    assert [i["roomid"] for i in items] == ["room-unbound-2", "room-unbound"]  # 消息数降序
    assert items[0]["message_count"] == 5
    assert all(i["roomid"] != "room-bound" for i in items)


def test_slot_window_ms_evening_to_midnight() -> None:
    """晚间时段 eh=24 时等价于次日 00:00，不触发 datetime hour=24 异常。"""
    service = ChatAnalysisReportService(AsyncMock())
    start_ms, end_ms = service._slot_window_ms(date(2026, 8, 5), "evening")
    from datetime import datetime as _dt

    start = _dt.fromtimestamp(start_ms / 1000, tz=CST)
    end = _dt.fromtimestamp(end_ms / 1000, tz=CST)
    assert start.strftime("%m-%d %H:%M") == "08-05 18:30"
    assert end.strftime("%m-%d %H:%M") == "08-06 00:00"
    assert end_ms > start_ms


def test_slot_window_ms_night_same_day() -> None:
    """凌晨时段 00:00-09:00 归当天报告：窗口不跨日，左闭右开。"""
    service = ChatAnalysisReportService(AsyncMock())
    start_ms, end_ms = service._slot_window_ms(date(2026, 8, 5), "night")
    from datetime import datetime as _dt

    start = _dt.fromtimestamp(start_ms / 1000, tz=CST)
    end = _dt.fromtimestamp(end_ms / 1000, tz=CST)
    assert start.strftime("%m-%d %H:%M") == "08-05 00:00"
    assert end.strftime("%m-%d %H:%M") == "08-05 09:00"
    assert end_ms > start_ms


def test_time_slots_and_labels_include_night() -> None:
    """时段常量与标签同步包含 night。"""
    assert TIME_SLOTS["night"] == (0, 0, 9, 0)
    assert SLOT_LABELS["night"] == "凌晨(00:00-09:00)"


def test_slot_labels_include_month_for_monthly_report() -> None:
    """month 为月报存储/展示槽：有标签、无配对窗口（不进 TIME_SLOTS）。"""
    assert SLOT_LABELS["month"] == "月报（整月）"
    assert "month" not in TIME_SLOTS


def test_dedup_bursts_drops_large_run_keeps_small() -> None:
    """连续重复 >= 阈值整段丢弃；小重复保留首条；threshold<=1 不去重。"""
    service = ChatAnalysisReportService(AsyncMock())

    def msg(sender: int, user: str, content: str, t: int) -> Dict[str, Any]:
        return {
            "msgid": f"m{t}",
            "sender_type": sender,
            "from_user": user,
            "content": content,
            "msgtime": t,
            "index": 0,
        }

    messages = [
        msg(3, "c1", "你好", 1),
        msg(3, "c1", "你好", 2),
        msg(3, "c1", "你好", 3),  # burst 3 < 5 → 保留首条
        msg(2, "s1", "spam", 4),
        msg(2, "s1", "spam", 5),
        msg(2, "s1", "spam", 6),
        msg(2, "s1", "spam", 7),
        msg(2, "s1", "spam", 8),  # burst 5 >= 5 → 整段丢弃
        msg(3, "c2", "bye", 9),  # 保留
    ]
    out = service._dedup_bursts(messages, 5)
    assert [m["content"] for m in out] == ["你好", "bye"]

    # threshold <= 1 → 不去重
    assert service._dedup_bursts(messages, 1) == messages


def test_drop_notice_messages_filters_maiqing_marker() -> None:
    """字面包含【麦擎咨询】整条丢弃；括号内带空格的变体/无括号提及不过滤。"""
    service = ChatAnalysisReportService(AsyncMock())

    def msg(mid: str, content: str) -> Dict[str, Any]:
        return {
            "msgid": mid,
            "sender_type": 3,
            "from_user": "c",
            "content": content,
            "msgtime": 0,
            "index": 0,
        }

    messages = [
        msg("1", "【麦擎咨询】广告"),
        msg("2", "【 麦擎咨询 】带空格"),  # 括号内带空格 → 不命中字面标识
        msg("3", "【麦擎咨询】\n换行广告"),  # 字面包含 → 命中
        msg("4", "正常咨询"),
        msg("5", "提到麦擎咨询但无括号"),
    ]
    out = service._drop_notice_messages(messages)
    assert [m["msgid"] for m in out] == ["2", "4", "5"]


# ─ _pack_customer_messages_for_intent 按条数打包 ─────────────────────


class TestIntentMessagePacking:
    """_pack_customer_messages_for_intent 按消息条数打包，控制单 chunk 输出体积。"""

    @staticmethod
    def _group(roomid: str, room_name: str, count: int, sender_type: int = 3) -> Tuple[str, str, List[dict]]:
        """构造一个含 count 条消息的群（默认全是客户消息）。"""
        msgs = [
            {
                "msgid": f"{roomid}_m{i}",
                "sender_type": sender_type,
                "content": f"内容{i}",
            }
            for i in range(count)
        ]
        return (roomid, room_name, msgs)

    def test_single_group_under_limit_returns_one_chunk(self) -> None:
        """消息数 < 上限时单 chunk 返回。"""
        service = ChatAnalysisReportService(AsyncMock())
        groups = [self._group("r1", "群一", 10)]
        chunks, valid = service._pack_customer_messages_for_intent(groups)
        assert len(chunks) == 1
        assert len(valid) == 10
        assert "群一" in chunks[0]

    def test_split_at_limit_boundary(self) -> None:
        """正好 = 上限 → 单 chunk；上限+1 → 2 chunk。"""
        from app.services.chat_analysis_report import (
            INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK,
        )

        service = ChatAnalysisReportService(AsyncMock())
        n = INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK

        chunks_eq, valid_eq = service._pack_customer_messages_for_intent([self._group("r1", "群一", n)])
        assert len(chunks_eq) == 1
        assert len(valid_eq) == n

        chunks_over, valid_over = service._pack_customer_messages_for_intent([self._group("r1", "群一", n + 1)])
        assert len(chunks_over) == 2
        assert len(valid_over) == n + 1

    def test_cross_group_chunk_re_emits_group_header(self) -> None:
        """某群消息跨越 chunk 边界时，下一 chunk 开头应重新 emit 该群头。"""
        from app.services.chat_analysis_report import (
            INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK,
        )

        service = ChatAnalysisReportService(AsyncMock())
        n = INTENT_CLASSIFY_MAX_MESSAGES_PER_CHUNK
        groups = [self._group("roomA", "群阿尔法", n + 5)]
        chunks, _ = service._pack_customer_messages_for_intent(groups)
        assert len(chunks) == 2
        first_line_second_chunk = chunks[1].splitlines()[0]
        assert "群阿尔法" in first_line_second_chunk
        assert first_line_second_chunk.startswith("===== 群:")


# ─ _analyze_dimensions 三维分两批合并 ───────────────────────────────


def _dim_msg(
    msgid: str,
    sender_type: int = 3,
    content: str = "咨询",
    from_user: str = "c1",
    t: int = 1,
) -> Dict[str, Any]:
    """构造单条群消息。"""
    return {
        "msgid": msgid,
        "sender_type": sender_type,
        "content": content,
        "msgtime": t,
        "from_user": from_user,
    }


def _batch_a_result(
    topic_suffix: str, msgid: str, top_questions: Optional[List[Any]] = None
) -> CustomerViewBatchResult:
    """构造批 A（客户视角）单 chunk 结果。"""
    return CustomerViewBatchResult(
        requirement=RequirementAnalysisResult(
            items=[
                RequirementItem(
                    issue_summary=f"问题{topic_suffix}",
                    requirement=f"需求{topic_suffix}",
                    priority="P1",
                    module="订单",
                    group="AI组",
                    evidence_message_ids=[msgid],
                )
            ],
        ),
        demand=DemandAnalysisResult(
            topics=[DemandTopic(topic=f"主题{topic_suffix}", count=2, evidence_message_ids=[msgid])],
            demands=[
                DemandItem(
                    category="consultation",
                    title=f"诉求{topic_suffix}",
                    detail="说明",
                    evidence_message_ids=[msgid],
                )
            ],
            top_questions=top_questions or [],
        ),
    )


def _batch_b_result(msgid: str) -> IssueViewBatchResult:
    """构造批 B（问题视角）单 chunk 结果。"""
    return IssueViewBatchResult(
        service_quality=ServiceQualityResult(
            resolution_rate=0.5,
            issues=[
                ServiceQualityIssue(
                    category="vague_answer",
                    description="d",
                    evidence_message_ids=[msgid],
                )
            ],
        ),
        product_issues=ProductIssuesResult(
            items=[ProductIssue(kind="product_pain", title="t", evidence_message_ids=[msgid])],
        ),
    )


class TestAnalyzeDimensions:
    """三维分析：每 chunk 两次批量调用、结果拆解与 reduce 复用、批间失败隔离。"""

    @pytest.fixture(autouse=True)
    def _fake_department_repo(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """打桩部门仓储：_analyze_dimensions 注入组枚举时返回空列表（单测无真实 DB）。"""

        class _FakeDeptRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def list_active(self) -> List[Any]:
                return []

        monkeypatch.setattr("app.services.chat_analysis_report.DepartmentRepository", _FakeDeptRepo)

    @staticmethod
    def _service() -> ChatAnalysisReportService:
        service = ChatAnalysisReportService(AsyncMock())
        service._report_date = date(2026, 8, 1)
        service._time_slot = "day"
        # 名称回填/需求客户回填依赖真实仓储查询，单测中置为空操作
        service._backfill_source_names = AsyncMock()
        service._resolve_requirement_customers = AsyncMock()
        return service

    @staticmethod
    def _groups() -> Groups:
        return [
            ("room-1", "群一", [_dim_msg("m1"), _dim_msg("m2", t=2)]),
        ]

    async def test_two_batch_map_invoke_calls_per_chunk_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """同一份切块只发起 2 次 map_invoke（批 A + 批 B），而非 6 次。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0", "chunk-1", "chunk-2"]),
        )
        captured: List[Dict[str, Any]] = []

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            captured.append(
                {
                    "prompt": prompt,
                    "model": model,
                    "chunks": list(chunks_text),
                    "label": dimension_label,
                }
            )
            return []

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        await service._analyze_dimensions(self._groups())

        assert len(captured) == 2
        labels = sorted(item["label"] for item in captured)
        assert labels == ["CustomerViewBatchResult", "IssueViewBatchResult"]
        prompts = {item["prompt"] for item in captured}
        assert build_customer_view_batch_prompt([]) in prompts
        assert ISSUE_VIEW_BATCH_PROMPT in prompts
        for item in captured:
            assert item["chunks"] == ["chunk-0", "chunk-1", "chunk-2"]

    async def test_batch_results_split_and_reduced(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """批结果拆解回三维模型，证据过滤生效。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0"]),
        )

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            if dimension_label == "CustomerViewBatchResult":
                # BAD_ID 条目验证证据过滤
                return [
                    _batch_a_result("X", "m1"),
                    _batch_a_result("Y", "BAD_ID"),
                ]
            return [_batch_b_result("m2")]

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        (
            requirement,
            demand,
            service_quality,
            product,
        ) = await service._analyze_dimensions(self._groups())

        assert [i.issue_summary for i in requirement.items] == ["问题X"]
        assert requirement.items[0].priority == "P1"
        assert [i.title for i in demand.demands] == ["诉求X"]
        assert demand.demands[0].category == "consultation"
        assert [t.topic for t in demand.topics] == ["主题X"]
        assert service_quality.resolution_rate == 0.5
        assert [i.category for i in service_quality.issues] == ["vague_answer"]
        assert product.items[0].evidence_message_ids == ["m2"]

    async def test_demand_failure_does_not_block_requirement(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """批 A 内 demand 维度 reduce 失败时输出空模型，需求清单不受影响。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0"]),
        )

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            if dimension_label == "CustomerViewBatchResult":
                return [_batch_a_result("X", "m1")]
            return [_batch_b_result("m2")]

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)

        def _boom(*args: Any) -> None:
            # 类方法被替换后首参为 self；仅对 demand 条目抛错，产品条目静默跳过
            items = args[1] if len(args) >= 2 else []
            if any(isinstance(i, DemandItem) for i in items):
                raise RuntimeError("demand resolve 失败")

        monkeypatch.setattr(
            "app.services.chat_analysis_report.ChatAnalysisReportService._resolve_source_from_evidence", _boom
        )
        (
            requirement,
            demand,
            service_quality,
            product,
        ) = await service._analyze_dimensions(self._groups())

        assert [i.issue_summary for i in requirement.items] == ["问题X"]
        assert demand == DemandAnalysisResult()
        assert len(service_quality.issues) == 1

    async def test_multi_chunk_topics_consolidated_with_fallback_merge(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """多 chunk 主题合并：LLM 合并失败时退化为按主题词去重累加。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0", "chunk-1"]),
        )

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            if dimension_label == "CustomerViewBatchResult":
                return [_batch_a_result("X", "m1"), _batch_a_result("X", "m2")]
            return []

        async def failing_invoke_json(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("合并调用失败")

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        monkeypatch.setattr("app.services.chat_analysis_report.invoke_json", failing_invoke_json)
        (_requirement, demand, _service_quality, _product) = await service._analyze_dimensions(self._groups())

        assert len(demand.topics) == 1
        assert demand.topics[0].topic == "主题X"
        assert demand.topics[0].count == 4

    async def test_multi_chunk_top_questions_merged_dedup_capped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """多 chunk 高频问题：同文本聚合 count、按 count 降序、截断 TOP 8（回归：曾直接拼接 526 条）。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0", "chunk-1"]),
        )
        top_a = [DemandQuestion(question=f"问题{i}", count=i, evidence_message_ids=["m1"]) for i in range(1, 11)]
        top_b = [DemandQuestion(question="问题5", count=7, evidence_message_ids=["m2"])] + [
            DemandQuestion(question=f"其他{i}", count=1, evidence_message_ids=["m2"]) for i in range(6)
        ]

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            if dimension_label == "CustomerViewBatchResult":
                return [
                    _batch_a_result("X", "m1", top_questions=top_a),
                    _batch_a_result("X", "m2", top_questions=top_b),
                ]
            return []

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)

        async def failing_invoke_json(*args, **kwargs):  # type: ignore[no-untyped-def]
            # 多 chunk 会触发 _consolidate_topics 真实 invoke_json → 创建进程级 LLMClient 单例，
            # 污染后续 test_llm 的单例断言，且可能真实外呼 LLM；mock 掉走确定性退化合并。
            raise RuntimeError("合并调用失败")

        monkeypatch.setattr("app.services.chat_analysis_report.invoke_json", failing_invoke_json)
        (_requirement, demand, _service_quality, _product) = await service._analyze_dimensions(self._groups())

        questions = demand.top_questions
        assert len(questions) == 8
        # 同文本聚合：问题5 = 5 + 7 = 12 居首；其余按 count 降序
        assert questions[0].question == "问题5"
        assert questions[0].count == 12
        assert questions[0].evidence_message_ids == ["m1", "m2"]
        assert [q.count for q in questions[1:]] == [10, 9, 8, 7, 6, 4, 3]

    async def test_batch_a_failure_does_not_affect_batch_b(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """批 A 全部 chunk 失败（返回空）时输出空模型，批 B 正常产出。"""
        service = self._service()
        monkeypatch.setattr(
            "app.services.chat_analysis_report.split_transcript",
            MagicMock(return_value=["chunk-0"]),
        )

        async def fake_map_invoke(
            prompt,
            model,
            chunks_text,
            dimension_label,
            report_date=None,
            time_slot=None,
            usage_tracker=None,
        ):  # type: ignore[no-untyped-def]
            if dimension_label == "CustomerViewBatchResult":
                return []
            return [_batch_b_result("m2")]

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        (
            requirement,
            demand,
            service_quality,
            product,
        ) = await service._analyze_dimensions(self._groups())

        assert requirement == RequirementAnalysisResult()
        assert demand == DemandAnalysisResult()
        assert len(service_quality.issues) == 1
        assert len(product.items) == 1

    async def test_empty_groups_returns_all_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """无消息时四维全部输出空模型，不调用 LLM。"""
        service = self._service()
        called = {"n": 0}

        async def fake_map_invoke(*args, **kwargs):  # type: ignore[no-untyped-def]
            called["n"] += 1
            return []

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        results = await service._analyze_dimensions([("room-1", "群一", [])])
        assert called["n"] == 0
        assert results == (
            RequirementAnalysisResult(),
            DemandAnalysisResult(),
            ServiceQualityResult(),
            ProductIssuesResult(),
        )


def _group_reply_service(
    dept_names: Optional[Dict[int, str]] = None,
    staff_by_wx: Optional[Dict[str, Any]] = None,
) -> ChatAnalysisReportService:
    """
    构造群回复统计测试用服务实例（部门名/在职员工主数据打桩为内存映射，不触库）。
    :param dept_names: 部门 id → 名称映射桩
    :type dept_names: Optional[Dict[int, str]]
    :param staff_by_wx: wx_user_id → 员工桩（SimpleNamespace，含 name/department_id）
    :type staff_by_wx: Optional[Dict[str, Any]]
    :return: 服务实例
    :rtype: ChatAnalysisReportService
    """
    service = ChatAnalysisReportService(db=None)  # type: ignore[arg-type]
    names = dept_names or {}
    staff = staff_by_wx or {}

    async def _stub_map(department_ids: List[int]) -> Dict[int, str]:
        return {i: names[i] for i in department_ids if i in names}

    async def _stub_staff(wx_user_ids: List[str]) -> Dict[str, Any]:
        return {w: staff[w] for w in wx_user_ids if w in staff}

    service._map_department_names = _stub_map  # type: ignore[method-assign]
    service._map_active_staff_by_wx = _stub_staff  # type: ignore[method-assign]
    return service


def _staff_message(wx: str, name: str, msgtime: int = 1000) -> Dict[str, Any]:
    """
    构造员工消息（sender_type=2）。
    :param wx: 发送人企微 userid
    :type wx: str
    :param name: 发送人昵称
    :type name: str
    :param msgtime: 消息时间（毫秒）
    :type msgtime: int
    :return: 消息字典
    :rtype: Dict[str, Any]
    """
    return {
        "sender_type": 2,
        "from_user": wx,
        "from_user_name": name,
        "msgtime": msgtime,
        "content": "x",
    }


class TestAggregateGroupReplyStats:
    """全群口径员工群回复统计（纯消息口径：发送过消息即计入，不依赖配对事件与绑定过滤）。"""

    async def test_send_message_counts_room_without_pairing(self) -> None:
        """
        员工发过消息即计入回复量（无需客户提问配对，绑定群/非绑定群一视同仁）；
        同群多条只计 1、跨群累计；无主数据部门字段为空。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            ("room-1", "群一", [_staff_message("wx-a", "张三"), _staff_message("wx-a", "张三")]),
            ("room-2", "群二", [_staff_message("wx-a", "张三")]),
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {"wx-a": 9})
        assert result == {
            "items": [
                {
                    "responder_wx_user_id": "wx-a",
                    "staff_name": "张三",
                    "department_id": None,
                    "department_name": "",
                    "replied_room_count": 2,
                    "message_count": 9,
                }
            ]
        }

    async def test_matched_staff_carries_department_from_master_data(self) -> None:
        """
        在职员工主数据匹配成功携带部门快照；未匹配发送者两字段为空。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            ("room-1", "群一", [_staff_message("wx-a", "张三"), _staff_message("wx-b", "李四")]),
        ]
        service = _group_reply_service(
            {101: "交付服务组"},
            staff_by_wx={"wx-a": SimpleNamespace(name="张三", department_id=101)},
        )
        result = await service._aggregate_group_reply_stats(groups, {})
        by_wx = {i["responder_wx_user_id"]: i for i in result["items"]}
        assert by_wx["wx-a"]["department_id"] == 101
        assert by_wx["wx-a"]["department_name"] == "交付服务组"
        assert by_wx["wx-b"]["department_id"] is None
        assert by_wx["wx-b"]["department_name"] == ""

    async def test_customer_and_missing_sender_skipped(self) -> None:
        """
        客户消息（sender_type=3）与 from_user 缺失的员工消息不参与统计。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    _staff_message("wx-a", "张三"),
                    {
                        "msgid": "c1",
                        "sender_type": 3,
                        "from_user": "cust",
                        "from_user_name": "客户",
                        "msgtime": 100,
                        "content": "x",
                    },
                    {
                        "msgid": "c2",
                        "sender_type": 2,
                        "from_user": "",
                        "from_user_name": "无名",
                        "msgtime": 110,
                        "content": "x",
                    },
                ],
            )
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {})
        assert [i["responder_wx_user_id"] for i in result["items"]] == ["wx-a"]
        assert result["items"][0]["replied_room_count"] == 1

    async def test_staff_without_message_excluded(self) -> None:
        """
        无消息的员工即使消息量表带值也不出现（纯消息口径以消息为准）。
        :return: None
        :rtype: None
        """
        result = await _group_reply_service()._aggregate_group_reply_stats([], {"wx-d": 5})
        assert result == {"items": []}

    async def test_name_fallback_master_data_over_nickname(self) -> None:
        """
        展示名优先级：在职主数据 name → 消息昵称 → "-"。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    _staff_message("wx-a", "昵称甲"),
                    _staff_message("wx-b", "李四"),
                    {"msgid": "m3", "sender_type": 2, "from_user": "wx-c", "msgtime": 120, "content": "x"},
                ],
            )
        ]
        service = _group_reply_service(staff_by_wx={"wx-a": SimpleNamespace(name="张三", department_id=None)})
        result = await service._aggregate_group_reply_stats(groups, {})
        name_by_wx = {i["responder_wx_user_id"]: i["staff_name"] for i in result["items"]}
        assert name_by_wx == {"wx-a": "张三", "wx-b": "李四", "wx-c": "-"}

    async def test_sorted_by_replied_room_count_desc(self) -> None:
        """
        结果按回复量(群)降序，同量按企微id字典序。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            ("room-1", "群一", [_staff_message("wx-b", "乙"), _staff_message("wx-a", "甲")]),
            ("room-2", "群二", [_staff_message("wx-a", "甲")]),
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {})
        assert [i["responder_wx_user_id"] for i in result["items"]] == ["wx-a", "wx-b"]


class TestGroupReplyStatsRoomDayScope:
    """群·日口径（distinct_by_day=True，月报）：按消息 msgtime 上海时区日期 × 群去重累加。"""

    @staticmethod
    def _msg_at(day: date, hour: int = 10) -> Dict[str, Any]:
        """
        构造指定日期的员工消息（wx-a，msgtime 为上海时区当日 hour 点整）。
        :param day: 消息日期
        :type day: date
        :param hour: 小时（10=day 槽 / 21=evening 槽）
        :type hour: int
        :return: 消息字典
        :rtype: Dict[str, Any]
        """
        ts = int(datetime(day.year, day.month, day.day, hour, 0, tzinfo=CST).timestamp() * 1000)
        return _staff_message("wx-a", "张三", msgtime=ts)

    async def test_room_day_scope_counts_per_day(self) -> None:
        """
        同群跨 3 个自然日记 3；另一群 1 个自然日记 1；合计 4。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    self._msg_at(date(2026, 8, 1)),
                    self._msg_at(date(2026, 8, 2)),
                    self._msg_at(date(2026, 8, 15)),
                ],
            ),
            ("room-2", "群二", [self._msg_at(date(2026, 8, 2))]),
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {}, distinct_by_day=True)
        assert result["items"][0]["replied_room_count"] == 4

    async def test_same_day_dual_slot_same_room_counted_once(self) -> None:
        """
        同一自然日 day/evening 时段同群多条消息只记 1（月报口径）。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            (
                "room-1",
                "群一",
                [self._msg_at(date(2026, 8, 2), hour=10), self._msg_at(date(2026, 8, 2), hour=21)],
            ),
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {}, distinct_by_day=True)
        assert result["items"][0]["replied_room_count"] == 1

    async def test_default_scope_keeps_room_dedup(self) -> None:
        """
        默认参数（日报）行为回归：跨日同群仍只记 1 个群。
        :return: None
        :rtype: None
        """
        groups: Groups = [
            ("room-1", "群一", [self._msg_at(date(2026, 8, 1)), self._msg_at(date(2026, 8, 2))]),
        ]
        result = await _group_reply_service()._aggregate_group_reply_stats(groups, {})
        assert result["items"][0]["replied_room_count"] == 1


class TestStaffTimelinessRoomDayScope:
    """员工时效双轨 + 未匹配回复人的群·日口径（distinct_by_day=True，月报）。"""

    @staticmethod
    def _event(roomid: str, report_day: date, **kw: Any) -> AttributionEvent:
        """
        构造带报告日期的归责事件（默认独占模式已回复事件）。
        :param roomid: 群 ID
        :type roomid: str
        :param report_day: 事件报告日期
        :type report_day: date
        :param kw: 其余字段覆盖
        :type kw: Any
        :return: 归责事件
        :rtype: AttributionEvent
        """
        base: Dict[str, Any] = {
            "staff_id": 1,
            "staff_name": "张三",
            "department_id": 10,
            "responder_wx_user_id": "wx-a",
            "roomid": roomid,
            "responsibility_mode": "exclusive",
            "reply_duration_seconds": 30,
            "is_timeout": False,
            "responder_type": 2,
            "assigned_staff_id": None,
            "report_date": report_day,
        }
        base.update(kw)
        return AttributionEvent(**base)

    async def test_exclusive_track_room_day_scope(self) -> None:
        """
        独占轨：同群跨 2 日记 2（群·日）；默认口径记 1（回归）。
        :return: None
        :rtype: None
        """
        events = [
            self._event("room-1", date(2026, 8, 1)),
            self._event("room-1", date(2026, 8, 2)),
            self._event("room-1", date(2026, 8, 2)),
        ]
        service = _group_reply_service({10: "交付服务组"})
        monthly = await service._aggregate_staff_timeliness(events, {}, {}, distinct_by_day=True)
        daily = await service._aggregate_staff_timeliness(events, {}, {})
        staff = monthly["exclusive"]["departments"][0]["staffs"][0]
        assert staff["replied_room_count"] == 2
        assert daily["exclusive"]["departments"][0]["staffs"][0]["replied_room_count"] == 1

    async def test_shared_track_room_day_scope(self) -> None:
        """
        共享轨个人首响贡献：同群跨 2 日记 2（群·日）。
        :return: None
        :rtype: None
        """
        events = [
            self._event("room-1", date(2026, 8, 1), responsibility_mode="shared"),
            self._event("room-1", date(2026, 8, 2), responsibility_mode="shared"),
        ]
        service = _group_reply_service({10: "交付服务组"})
        monthly = await service._aggregate_staff_timeliness(events, {}, {}, distinct_by_day=True)
        contrib = monthly["shared"]["individual_contrib"][0]
        assert contrib["replied_room_count"] == 2

    async def test_unmatched_room_day_scope(self) -> None:
        """
        未匹配回复人：同群跨 2 日记 2（群·日）；默认口径记 1（回归）。
        :return: None
        :rtype: None
        """
        events = [
            self._event(
                "room-9",
                date(2026, 8, 1),
                staff_id=None,
                staff_name=None,
                department_id=None,
                responsibility_mode=None,
            ),
            self._event(
                "room-9",
                date(2026, 8, 3),
                staff_id=None,
                staff_name=None,
                department_id=None,
                responsibility_mode=None,
            ),
        ]
        service = _group_reply_service()
        monthly = await service._aggregate_staff_timeliness(events, {}, {}, distinct_by_day=True)
        daily = await service._aggregate_staff_timeliness(events, {}, {})
        assert monthly["unmatched_responders"][0]["replied_room_count"] == 2
        assert daily["unmatched_responders"][0]["replied_room_count"] == 1


# ─ date 级 LLM 分析（一次计算、三槽复用）─────────────────────────


def _date_level_service(db: Any, records: List[Any]) -> ChatAnalysisReportService:
    """
    构造 date 级编排测试用服务实例（仓储/配对/部门全部打桩，不触库与 LLM）。

    :param db: mock db
    :param records: 群日记录列表
    :return: 服务实例
    :rtype: ChatAnalysisReportService
    """

    async def _fake_build_events(*args: Any, **kwargs: Any) -> Tuple[List[Any], Dict[str, Any]]:
        # 回显第 4 个位置参数（exclude_msgids 集合），与真实 _build_events 口径一致
        exclude = args[3]
        return [], {"excluded_msgids": sorted(exclude), "excluded_count": len(exclude)}

    service = ChatAnalysisReportService(db)
    service._load_group_records = AsyncMock(return_value=records)
    service.repository.get_by_date_and_slot = AsyncMock(return_value=None)
    service.repository.replace_events = AsyncMock()
    service.repository.aggregate_overview = AsyncMock(return_value={})
    service.repository.list_slot_events = AsyncMock(return_value=[])
    service.repository.aggregate_customer_volume = AsyncMock(return_value=[])
    service._build_events = AsyncMock(side_effect=_fake_build_events)
    service._map_department_names = AsyncMock(return_value={})
    # 无实施组配置：纪要识别零条目，不触 repo
    service._collect_minutes_entries = AsyncMock(return_value=([], []))
    return service


@pytest.mark.asyncio
async def test_process_date_runs_llm_once_across_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    process_date 三槽只触发一次意图分类与一次三维分析；三槽报告复用同一份 LLM 结果。
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    db = AsyncMock()
    db.add = MagicMock()
    record = SimpleNamespace(
        roomid="room-1",
        room_name="群一",
        messages_json=[
            _customer_message("q1", "退款什么时候到账？"),
            _customer_message("ending", "好的"),
        ],
    )
    service = _date_level_service(db, [record])
    service._classify_message_intents = AsyncMock(return_value={"ending"})
    requirement = RequirementAnalysisResult(
        items=[
            RequirementItem(
                issue_summary="退款进度查询高频",
                requirement="提供退款进度自助查询入口",
                priority="P2",
                module="财务",
                group="AI组",
                evidence_message_ids=["q1"],
            )
        ]
    )
    service._analyze_dimensions = AsyncMock(
        return_value=(
            requirement,
            DemandAnalysisResult(
                demands=[DemandItem(category="order", title="催发货", detail="d", evidence_message_ids=["q1"])],
                topics=[DemandTopic(topic="物流", count=1, evidence_message_ids=["q1"])],
            ),
            ServiceQualityResult(),
            ProductIssuesResult(),
        )
    )

    outcomes = await service.process_date(date(2026, 8, 31), skip_llm=False)

    assert outcomes == {"day": "succeeded", "evening": "succeeded", "night": "succeeded"}
    service._classify_message_intents.assert_awaited_once()
    service._analyze_dimensions.assert_awaited_once()
    reports = [call.args[0] for call in db.add.call_args_list]
    assert len(reports) == 3
    # 三槽 LLM 分析段与意图排除集为同一份结果
    assert all(
        r.requirement_analysis_json["groups"][0]["items"][0]["issue_summary"] == "退款进度查询高频" for r in reports
    )
    assert all(r.requirement_analysis_json["summary"]["item_count"] == 1 for r in reports)
    # 三槽诉求内容分析为同一份结果（原始结构落库，不分组）
    assert all(r.demand_analysis_json["demands"][0]["title"] == "催发货" for r in reports)
    assert all(r.demand_analysis_json["topics"][0]["topic"] == "物流" for r in reports)
    assert all(r.intent_classification_json["excluded_count"] == 1 for r in reports)


@pytest.mark.asyncio
async def test_process_date_skips_llm_when_all_slots_skippable(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    全部时段已成功且源数据指纹一致时，重跑不触发任何 LLM 调用（幂等不重复计费）。
    """
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    db = AsyncMock()
    record = SimpleNamespace(roomid="room-1", room_name="群一", messages_json=[_customer_message("q1", "咨询")])
    service = _date_level_service(db, [record])
    groups, _, _ = service._build_groups_raw([record])
    fingerprint = service.source_fingerprint([(roomid, msgs) for roomid, _, msgs in groups])
    service.repository.get_by_date_and_slot = AsyncMock(
        return_value=SimpleNamespace(status="succeeded", source_fingerprint=fingerprint, retry_count=0)
    )
    service._classify_message_intents = AsyncMock(side_effect=AssertionError("不得调用 LLM 意图分类"))
    service._analyze_dimensions = AsyncMock(side_effect=AssertionError("不得调用 LLM 分析"))

    outcomes = await service.process_date(date(2026, 8, 31), skip_llm=False)

    assert outcomes == {"day": "skipped", "evening": "skipped", "night": "skipped"}
    service._classify_message_intents.assert_not_awaited()
    service._analyze_dimensions.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_date_max_llm_rooms_trims_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    """max_llm_rooms 在 date 级路径生效：三维分析仅收到消息最多的前 N 群。"""
    monkeypatch.setattr(
        "app.services.chat_analysis_report.get_llm",
        lambda: SimpleNamespace(model_name="test-model"),
    )
    monkeypatch.setattr(
        "app.services.chat_analysis_report.map_roomid_to_bound_responders",
        AsyncMock(return_value={}),
    )
    db = AsyncMock()
    db.add = MagicMock()
    big = SimpleNamespace(
        roomid="room-big",
        room_name="大群",
        messages_json=[_customer_message(f"b{i}", f"咨询内容{i}") for i in range(5)],
    )
    small = SimpleNamespace(roomid="room-small", room_name="小群", messages_json=[_customer_message("s1", "咨询")])
    service = _date_level_service(db, [small, big])
    service._classify_message_intents = AsyncMock(return_value=set())
    service._analyze_dimensions = AsyncMock(
        return_value=(RequirementAnalysisResult(), ServiceQualityResult(), ProductIssuesResult())
    )

    await service.process_date(date(2026, 8, 31), skip_llm=False, max_llm_rooms=1)

    trimmed_groups = service._analyze_dimensions.await_args.args[0]
    assert [g[0] for g in trimmed_groups] == ["room-big"]


# ─ msgid 短编号编解码（_TranscriptCodec）────────────────────────


class TestTranscriptCodec:
    """短编号映射：双向一致、decode 幂等、transcript 渲染替换、未知引用剔除。"""

    @staticmethod
    def _long_msgid(suffix: str) -> str:
        return f"14148614770379753{suffix}_1788159069274_external"

    def test_roundtrip_and_idempotent_decode(self) -> None:
        service = ChatAnalysisReportService(AsyncMock())
        real1, real2 = self._long_msgid("378"), self._long_msgid("379")
        groups: Groups = [("room-1", "群一", [_dim_msg(real1), _dim_msg(real2, t=2)])]
        codec = service._build_transcript_codec(groups)

        assert codec.assign(real1) == "m1"
        assert codec.assign(real1) == "m1"  # 稳定复用
        assert codec.decode("m1") == real1
        assert codec.decode(real1) == real1  # 真实 msgid 幂等透传
        assert codec.decode("m999") is None  # 未知引用

    def test_transcript_renders_short_ids(self) -> None:
        service = ChatAnalysisReportService(AsyncMock())
        real1 = self._long_msgid("378")
        groups: Groups = [("room-1", "群一", [_dim_msg(real1)])]
        codec = service._build_transcript_codec(groups)

        transcript, valid = service._format_multi_group_transcript(groups, codec)

        assert "[m1]" in transcript
        assert real1 not in transcript  # 长数字串不再进入输入
        assert valid == {real1}  # valid 集合仍为真实 msgid

    @pytest.mark.asyncio
    async def test_intent_results_decoded_and_unknown_dropped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """LLM 返回短编号的意图结果回映射真实 msgid；未知短编号条目剔除。"""
        service = ChatAnalysisReportService(AsyncMock())
        service._report_date = date(2026, 8, 1)
        real1 = self._long_msgid("378")
        groups: Groups = [("room-1", "群一", [_dim_msg(real1, content="咨询退款进度")])]
        codec = service._build_transcript_codec(groups)

        async def fake_map_invoke(
            prompt, model, chunks_text, dimension_label, report_date=None, time_slot=None, usage_tracker=None
        ):  # type: ignore[no-untyped-def]
            return [
                IntentClassificationResult(
                    items=[
                        MessageIntentItem(msgid="m1", intent="acknowledgment"),
                        MessageIntentItem(msgid="m-fabricated", intent="noise"),
                    ]
                )
            ]

        monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
        excluded = await service._classify_message_intents(groups, codec)
        assert excluded == {real1}


# ─ 意图确定性预过滤 ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_intent_prefilter_short_ack_and_placeholder_skip_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    短收尾词与图片占位消息直接排除（不进入 LLM 打包）；真实咨询照常送 LLM。
    """
    monkeypatch.setattr(settings, "CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED", True)
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    groups: Groups = [
        (
            "room-1",
            "群一",
            [
                _dim_msg("m-ack", content="好的"),
                _dim_msg("m-img", content="【图片】"),
                _dim_msg("m-ask", content="退款什么时候到账？麻烦尽快处理一下"),
            ],
        )
    ]

    captured_chunks: List[List[str]] = []

    async def fake_map_invoke(
        prompt, model, chunks_text, dimension_label, report_date=None, time_slot=None, usage_tracker=None
    ):  # type: ignore[no-untyped-def]
        captured_chunks.append(list(chunks_text))
        return [IntentClassificationResult(items=[MessageIntentItem(msgid="m-ask", intent="consultation")])]

    monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
    excluded = await service._classify_message_intents(groups)

    assert "m-ack" in excluded and "m-img" in excluded  # 预过滤直接排除
    assert "m-ask" not in excluded  # 咨询消息保留
    joined = "\n".join(captured_chunks[0])
    assert "m-ack" not in joined and "m-img" not in joined  # 未送 LLM


# ─ 两批合一开关（CHAT_ANALYSIS_MERGE_BATCHES）────────────────────


@pytest.mark.asyncio
async def test_merge_batches_single_map_invoke(monkeypatch: pytest.MonkeyPatch) -> None:
    """合批开关开启时单次 map_invoke 输出三段，结果拆解回三维模型。"""
    monkeypatch.setattr(settings, "CHAT_ANALYSIS_MERGE_BATCHES", True)
    service = ChatAnalysisReportService(AsyncMock())
    service._report_date = date(2026, 8, 1)
    service._time_slot = "day"
    service._backfill_source_names = AsyncMock()
    service._resolve_requirement_customers = AsyncMock()
    monkeypatch.setattr(
        "app.services.chat_analysis_report.split_transcript",
        MagicMock(return_value=["chunk-0"]),
    )

    class _FakeDeptRepo:
        def __init__(self, db: Any) -> None:
            pass

        async def list_active(self) -> List[Any]:
            return []

    monkeypatch.setattr("app.services.chat_analysis_report.DepartmentRepository", _FakeDeptRepo)

    from app.agents.chat_analysis_report.prompts import build_merged_view_batch_prompt
    from app.agents.chat_analysis_report.schemas import DayViewBatchResult

    captured: List[Dict[str, Any]] = []

    async def fake_map_invoke(
        prompt, model, chunks_text, dimension_label, report_date=None, time_slot=None, usage_tracker=None
    ):  # type: ignore[no-untyped-def]
        captured.append({"prompt": prompt, "model": model, "label": dimension_label})
        return [
            DayViewBatchResult(
                requirement=RequirementAnalysisResult(
                    items=[
                        RequirementItem(
                            issue_summary="合并需求问题",
                            requirement="合并需求",
                            priority="P1",
                            evidence_message_ids=["m1"],
                        )
                    ]
                ),
                service_quality=ServiceQualityResult(resolution_rate=0.8),
                product_issues=ProductIssuesResult(
                    items=[ProductIssue(kind="product_pain", title="t", evidence_message_ids=["m1"])]
                ),
            )
        ]

    monkeypatch.setattr("app.services.chat_analysis_report.map_invoke", fake_map_invoke)
    requirement, demand, service_quality, product = await service._analyze_dimensions(
        [("room-1", "群一", [_dim_msg("m1")])]
    )

    assert len(captured) == 1
    assert captured[0]["label"] == "DayViewBatchResult"
    assert captured[0]["model"] is DayViewBatchResult
    assert build_merged_view_batch_prompt([]) in captured[0]["prompt"]
    assert [i.issue_summary for i in requirement.items] == ["合并需求问题"]
    assert demand == DemandAnalysisResult()
    assert service_quality.resolution_rate == 0.8
    assert product.items[0].evidence_message_ids == ["m1"]


# ─ v5 提示词瘦身与枚举约束 ───────────────────────────────────────


class TestPromptSlimmingV5:
    """v5/v6：需求清单 prompt（组枚举注入 + P1-P3 口径）与输出规模硬约束。"""

    def test_intent_prompt_has_no_reason_and_uses_short_id(self) -> None:
        """意图提示词要求原样返回短编号，且不再要求输出 reason 字段。"""
        from app.agents.chat_analysis_report.prompts import INTENT_CLASSIFY_PROMPT, PROMPT_VERSION

        assert PROMPT_VERSION == "v6"
        assert '"reason"' not in INTENT_CLASSIFY_PROMPT  # 返回 JSON 示例不含 reason 键
        assert "编号" in INTENT_CLASSIFY_PROMPT  # 短编号指令

    def test_demand_prompt_restored_with_six_categories(self) -> None:
        """v6：诉求内容分析 prompt 恢复并入客户视角批（六类枚举 + 条数上限）。"""
        from app.agents.chat_analysis_report.prompts import (
            DEMAND_PROMPT,
            build_customer_view_batch_prompt,
            build_merged_view_batch_prompt,
        )

        for category in ("consultation", "feedback", "complaint", "suggestion", "order", "irrelevant"):
            assert category in DEMAND_PROMPT
        assert "topics ≤8" in DEMAND_PROMPT and "demands ≤15" in DEMAND_PROMPT
        customer_prompt = build_customer_view_batch_prompt(["AI组"])
        assert "【demand - 诉求内容分析】" in customer_prompt
        assert '"requirement": <需求清单 JSON>, "demand": <诉求分析 JSON>' in customer_prompt
        merged_prompt = build_merged_view_batch_prompt(["AI组"])
        assert '"demand": <诉求分析 JSON>' in merged_prompt

    def test_requirement_prompt_injects_group_candidates(self) -> None:
        """需求清单 prompt 注入部门组枚举（含「待定」兜底）与 P1-P3 口径。"""
        from app.agents.chat_analysis_report.prompts import build_requirement_prompt

        prompt = build_requirement_prompt(["AI组", "交付组"])
        assert "AI组、交付组、待定" in prompt
        assert "P1" in prompt and "P2" in prompt and "P3" in prompt
        assert "items ≤15" in prompt
        assert "≤120字" in prompt  # issue_summary 限长放宽

    def test_dimension_prompts_carry_size_limits(self) -> None:
        """三维提示词携带限长与条数上限文案。"""
        from app.agents.chat_analysis_report.prompts import (
            PRODUCT_ISSUES_PROMPT,
            SERVICE_QUALITY_PROMPT,
            build_requirement_prompt,
        )

        requirement_prompt = build_requirement_prompt(["AI组"])
        assert "≤120字" in requirement_prompt and "≤80字" in requirement_prompt
        assert "≤50字" in SERVICE_QUALITY_PROMPT
        assert "issues ≤10" in SERVICE_QUALITY_PROMPT
        assert "items ≤10" in PRODUCT_ISSUES_PROMPT

    def test_intent_enum_rejects_invalid_value(self) -> None:
        """intent 为 Literal 枚举：非法取值在校验层被拒（配合逐项容错剔除坏条目）。"""
        import pytest as _pytest
        from pydantic import ValidationError

        with _pytest.raises(ValidationError):
            MessageIntentItem(msgid="m1", intent="bogus")  # type: ignore[arg-type]


# ─ 统一栏目导出（export_report_module：timeout/requirement/all）───────────────────


class TestExportReportModule:
    """统一导出：月份解析、文件名、表头、空清单、筛选参数透传。"""

    @staticmethod
    def _event(msgid: str, duration: Optional[int]) -> SimpleNamespace:
        """构造清单事件轻量对象。"""
        return SimpleNamespace(
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c1",
            customer_name="张三",
            question_content="怎么下单",
            question_msgtime=1756080000000,
            reply_duration_seconds=duration,
            responder_type=2,
            staff_name="李四",
            is_timeout=True if duration else None,
        )

    @staticmethod
    def _report(requirement: Optional[Dict[str, Any]] = None) -> SimpleNamespace:
        """构造 succeeded 报告轻量对象。"""
        return SimpleNamespace(
            status="succeeded",
            overview_json={"total_turns": 10, "timeout_count": 1, "unanswered_count": 0},
            staff_snapshot_json={},
            group_reply_stats_json={},
            customer_volume_json={},
            behavior_analysis_json={"customer_message_count": 5},
            requirement_analysis_json=requirement,
            demand_analysis_json=None,
            service_quality_json={},
            product_issues_json={},
            minutes_json=None,
        )

    @staticmethod
    def _fake_repo_factory(report: SimpleNamespace, captured: Dict[str, Any]) -> Any:
        """构造假仓储：get_by_date_and_slot 返回报告；区间查询捕获参数。"""

        class _FakeRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_date_and_slot(self, target, slot):  # type: ignore[no-untyped-def]
                return report

            async def list_all_timeout_conversations_range(
                self, start_date, end_date, slots, keyword=None, responder=None, status=None
            ):  # type: ignore[no-untyped-def]
                captured["start"] = start_date
                captured["end"] = end_date
                captured["slots"] = slots
                captured["kwargs"] = {"keyword": keyword, "responder": responder, "status": status}
                if keyword:  # 关键字筛选由调用方透传，模拟命中过滤
                    return []
                return [TestExportReportModule._event("q1", 975)]

        return _FakeRepo

    async def test_monthly_timeout_filename_and_rows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """月报 timeout 导出：文件名带月份与栏目名；行数据复用表头与格式化。"""
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services import chat_analysis_export as export_mod

        captured: Dict[str, Any] = {}
        monkeypatch.setattr(
            export_mod, "ChatAnalysisReportRepository", self._fake_repo_factory(self._report(), captured)
        )
        filename, content_b64 = await export_mod.export_report_module(
            AsyncMock(), report_month="2026-08", module="timeout"
        )

        assert filename == "chat_report_2026-08_月报_超时会话清单.xlsx"
        assert (captured["start"], captured["end"]) == (date(2026, 8, 1), date(2026, 8, 31))
        assert captured["slots"] == ("day",)
        import base64

        rows = list(load_workbook(BytesIO(base64.b64decode(content_b64))).active.iter_rows(values_only=True))
        assert rows[0] == ("群名", "客户", "问题", "提问时间", "回复人", "等待时长", "是否超时")
        assert rows[1][0] == "观麦1群"
        assert rows[1][5] == "17分钟"  # 975s 分钟粒度向上取整

    async def test_monthly_all_multi_sheet_and_filter_passthrough(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """月报 all：overview + timeout 两个 sheet；筛选参数透传到区间查询。"""
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services import chat_analysis_export as export_mod

        captured: Dict[str, Any] = {}
        monkeypatch.setattr(
            export_mod, "ChatAnalysisReportRepository", self._fake_repo_factory(self._report(), captured)
        )
        filename, content_b64 = await export_mod.export_report_module(
            AsyncMock(),
            report_month="2026-08",
            module="all",
            filters=export_mod.ExportFilters(keyword="张三", status="unanswered"),
        )

        assert filename == "chat_report_2026-08_月报_全量导出.xlsx"
        assert captured["kwargs"] == {"keyword": "张三", "responder": None, "status": "unanswered"}
        import base64

        workbook = load_workbook(BytesIO(base64.b64decode(content_b64)))
        assert "一览图KPI" in workbook.sheetnames
        assert "行为数据" in workbook.sheetnames
        assert "超时会话清单" not in workbook.sheetnames  # 关键字模拟过滤后为空，跳过

    async def test_requirement_filters_apply(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """日报 requirement 导出：group/priority/biz_module/text 筛选同口径生效。"""
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services import chat_analysis_export as export_mod

        report = self._report(
            requirement={
                "groups": [
                    {
                        "group_name": "AI组",
                        "items": [
                            {
                                "issue_summary": "问题A",
                                "requirement": "需求A",
                                "priority": "P1",
                                "module": "订单",
                                "customers": [{"customer_name": "客户A", "room_name": "群A"}],
                            },
                            {
                                "issue_summary": "问题B",
                                "requirement": "需求B",
                                "priority": "P2",
                                "module": "采购",
                                "customers": [],
                            },
                        ],
                    }
                ],
                "summary": {"group_count": 1, "item_count": 2, "p1_count": 1, "customer_count": 1},
            }
        )

        class _FakeRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_date_and_slot(self, target, slot):  # type: ignore[no-untyped-def]
                return report

        monkeypatch.setattr(export_mod, "ChatAnalysisReportRepository", _FakeRepo)
        import base64

        # priority=P1 → 仅问题A
        _, b64_p1 = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="requirement",
            filters=export_mod.ExportFilters(priority="P1"),
        )
        rows = list(load_workbook(BytesIO(base64.b64decode(b64_p1))).active.iter_rows(values_only=True))
        assert len(rows) == 2 and rows[1][3] == "P1"

        # text=客户A → 命中来源客户 → 仅问题A
        _, b64_text = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="requirement",
            filters=export_mod.ExportFilters(text="客户A"),
        )
        rows_text = list(load_workbook(BytesIO(base64.b64decode(b64_text))).active.iter_rows(values_only=True))
        assert len(rows_text) == 2 and rows_text[1][5].startswith("客户A")

        # biz_module=订单 → 仅问题A
        _, b64_mod = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="requirement",
            filters=export_mod.ExportFilters(biz_module="订单"),
        )
        assert len(list(load_workbook(BytesIO(base64.b64decode(b64_mod))).active.iter_rows(values_only=True))) == 2

    async def test_demand_export_groups_and_filters_apply(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """日报 demand 导出：按负责人部门分组、分类中文列、组别/分类筛选生效。"""
        import base64
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services import chat_analysis_export as export_mod

        report = SimpleNamespace(
            status="succeeded",
            demand_analysis_json={
                "topics": [],
                "demands": [
                    {
                        "category": "consultation",
                        "title": "咨询A",
                        "detail": "d1",
                        "customer_name": "客户A",
                        "roomid": "room-1",
                        "room_name": "群一",
                        "evidence_message_ids": ["m1"],
                    },
                    {
                        "category": "complaint",
                        "title": "投诉B",
                        "detail": "d2",
                        "customer_name": "客户B",
                        "roomid": "room-9",
                        "room_name": "群九",
                        "evidence_message_ids": ["m2"],
                    },
                ],
                "top_questions": [],
            },
        )

        class _FakeRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_date_and_slot(self, target, slot):  # type: ignore[no-untyped-def]
                return report

        async def fake_map_roomid_to_owner_departments(db, roomids):  # type: ignore[no-untyped-def]
            return {"room-1": "AI组"}

        class _FakeDeptRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def list_active(self) -> List[Any]:
                return [SimpleNamespace(name="AI组")]

        monkeypatch.setattr(export_mod, "ChatAnalysisReportRepository", _FakeRepo)
        monkeypatch.setattr(export_mod, "map_roomid_to_owner_departments", fake_map_roomid_to_owner_departments)
        monkeypatch.setattr(export_mod, "DepartmentRepository", _FakeDeptRepo)

        # 无筛选：AI组 + 未绑定 两行，分类中文
        filename, b64_all = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="demand",
        )
        assert "诉求内容分析" in filename
        sheet = load_workbook(BytesIO(base64.b64decode(b64_all))).active
        rows = list(sheet.iter_rows(values_only=True))
        assert rows[0] == ("组别", "诉求分类", "诉求标题", "说明", "来源客户")
        assert [r[0] for r in rows[1:]] == ["AI组", "未绑定"]
        assert [r[1] for r in rows[1:]] == ["咨询", "投诉"]

        # 组别=AI组 + 分类=complaint 组合筛选 → 无命中行，返回空导出
        _, b64_none = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="demand",
            filters=export_mod.ExportFilters(demand_group="AI组", demand_category="complaint"),
        )
        assert b64_none == ""

        # 分类=complaint → 仅未绑定组的投诉行
        _, b64_cat = await export_mod.export_report_module(
            AsyncMock(),
            report_date_str="2026-08-01",
            module="demand",
            filters=export_mod.ExportFilters(demand_category="complaint"),
        )
        rows_cat = list(load_workbook(BytesIO(base64.b64decode(b64_cat))).active.iter_rows(values_only=True))
        assert len(rows_cat) == 2 and rows_cat[1][0] == "未绑定" and rows_cat[1][2] == "投诉B"

    async def test_empty_report_returns_empty_tuple(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """栏目全部无数据时返回 ("", "")，由端点分流业务错误。"""
        from app.services import chat_analysis_export as export_mod

        class _FakeRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_date_and_slot(self, target, slot):  # type: ignore[no-untyped-def]
                return TestExportReportModule._report()

        monkeypatch.setattr(export_mod, "ChatAnalysisReportRepository", _FakeRepo)
        result = await export_mod.export_report_module(AsyncMock(), report_date_str="2026-08-01", module="requirement")
        assert result == ("", "")

    async def test_invalid_month_raises(self) -> None:
        """report_month 非法（非 YYYY-MM 结构）在服务层解析失败抛 ValueError。"""
        from app.services.chat_analysis_export import export_report_module

        with pytest.raises(ValueError):
            await export_report_module(AsyncMock(), report_month="2026/08", module="timeout")


# ─ 需求清单规整与载荷构建 ────────────────────────────────────────


class TestRequirementPayload:
    """_normalize_requirement_items / _build_requirement_payload：优先级归一、组枚举、分组排序与 summary。"""

    @staticmethod
    def _item(issue: str, priority: str, group: str, module: str = "订单") -> "RequirementItem":
        """构造需求条目。"""
        return RequirementItem(
            issue_summary=issue,
            requirement=f"提炼-{issue}",
            priority=priority,
            module=module,
            group=group,
            evidence_message_ids=["m1"],
        )

    def test_normalize_priority_and_group(self) -> None:
        """非法优先级降为 P3；组不在枚举内归「待定」。"""
        service = ChatAnalysisReportService(AsyncMock())
        items = [
            self._item("A", "p1", "AI组"),
            self._item("B", "PX", "AI组"),
            self._item("C", "P2", "不存在的组"),
        ]
        service._normalize_requirement_items(items, {"AI组", "待定"})
        assert [i.priority for i in items] == ["P1", "P3", "P2"]
        assert [i.group for i in items] == ["AI组", "AI组", "待定"]

    def test_build_payload_groups_and_summary(self) -> None:
        """载荷按组分组（待定置末、组内 P1→P3）、summary 服务端计算。"""
        service = ChatAnalysisReportService(AsyncMock())
        result = RequirementAnalysisResult(
            items=[
                self._item("A1", "P2", "交付组"),
                self._item("A2", "P1", "交付组"),
                self._item("B1", "P1", "AI组"),
                self._item("C1", "P3", "待定"),
            ]
        )
        payload = service._build_requirement_payload(result)
        assert [g["group_name"] for g in payload["groups"]] == ["AI组", "交付组", "待定"]
        assert [i["priority"] for i in payload["groups"][1]["items"]] == ["P1", "P2"]
        assert payload["summary"] == {
            "group_count": 3,
            "item_count": 4,
            "p1_count": 2,
            "customer_count": 0,
        }

    async def test_resolve_customers_from_evidence(self) -> None:
        """从证据消息反查多客户来源（去重 + 上限），名称经仓储映射补齐。"""
        service = ChatAnalysisReportService(AsyncMock())
        groups: Groups = [
            (
                "room-1",
                "群一",
                [
                    _dim_msg("m1", sender_type=3, from_user="c1"),
                    _dim_msg("m2", sender_type=3, from_user="c2"),
                    _dim_msg("m3", sender_type=3, from_user="c1"),  # 重复客户去重
                    _dim_msg("m4", sender_type=2, from_user="staff1"),  # 员工消息不计
                ],
            )
        ]
        item = self._item("A", "P1", "AI组")
        item.evidence_message_ids = ["m1", "m2", "m3", "m4"]
        # 仓储映射打桩：roomid/客户名回填

        monkeypatch_room = {"roomid_map": {"room-1": "群一"}}
        monkeypatch_customer = {"c1": SimpleNamespace(name="客户一"), "c2": SimpleNamespace(name="客户二")}

        async def fake_room_map(roomids):  # type: ignore[no-untyped-def]
            return monkeypatch_room["roomid_map"]

        async def fake_customer_map(ids):  # type: ignore[no-untyped-def]
            return {i: monkeypatch_customer[i] for i in ids if i in monkeypatch_customer}

        import app.services.chat_analysis_report as svc_mod

        original_room = svc_mod.RoomRepository
        original_customer = svc_mod.WecomExternalUserRepository

        class _FakeRoomRepo:
            def __init__(self, db: Any) -> None:
                pass

            map_roomid_to_room_name = staticmethod(fake_room_map)

        class _FakeCustomerRepo:
            def __init__(self, db: Any) -> None:
                pass

            batch_get_by_wx_user_ids = staticmethod(fake_customer_map)

        svc_mod.RoomRepository = _FakeRoomRepo
        svc_mod.WecomExternalUserRepository = _FakeCustomerRepo
        try:
            await service._resolve_requirement_customers([item], groups)
        finally:
            svc_mod.RoomRepository = original_room
            svc_mod.WecomExternalUserRepository = original_customer

        assert [(c.customer_wx_user_id, c.room_name, c.customer_name) for c in item.customers] == [
            ("c1", "群一", "客户一"),
            ("c2", "群一", "客户二"),
        ]


# ─ 非法控制字符净化（IllegalCharacterError 回归）───────────────────


class TestXlsxIllegalCharSanitize:
    """消息原文携带 \x0b 等 XML 非法控制字符时导出不抛异常（线上 2026-08 实测回归）。"""

    @staticmethod
    def _dirty_event() -> SimpleNamespace:
        """构造含垂直制表符的线上实测形态事件。"""
        return SimpleNamespace(
            roomid="room-1",
            room_name="观麦1群",
            customer_wx_user_id="c1",
            customer_name="张三",
            question_content="为了后续提升贵司的商品识别准确率~\x0b①录单人员数量及上班时段：4个\x0b②每日平均订单量：50多张",
            question_msgtime=1756080000000,
            reply_duration_seconds=960,
            responder_type=2,
            staff_name="李四\x0b测试",
            is_timeout=True,
        )

    def test_build_timeout_xlsx_sanitizes_control_chars(self) -> None:
        """含 \\x0b 的群名/客户/问题/回复人不抛 IllegalCharacterError，控制符替换为空格。"""
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services.chat_analysis_export import build_timeout_xlsx

        xlsx_bytes = build_timeout_xlsx([self._dirty_event()])  # 不抛异常即通过
        rows = list(load_workbook(BytesIO(xlsx_bytes)).active.iter_rows(values_only=True))
        assert rows[1][2].startswith("为了后续提升贵司的商品识别准确率~ ①")  # \x0b → 空格
        assert "\x0b" not in rows[1][2] and "\x0b" not in rows[1][4]

    async def test_monthly_export_with_dirty_content_succeeds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """月度导出端到端：区间返回含脏字符事件时正常产出 xlsx。"""
        import base64
        from io import BytesIO

        from openpyxl import load_workbook

        from app.services import chat_analysis_export as export_mod

        class _FakeRepo:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_date_and_slot(self, target, slot):  # type: ignore[no-untyped-def]
                return TestExportReportModule._report()

            async def list_all_timeout_conversations_range(
                self, start_date, end_date, slots, keyword=None, responder=None, status=None
            ):  # type: ignore[no-untyped-def]
                return [TestXlsxIllegalCharSanitize._dirty_event()]

        monkeypatch.setattr(export_mod, "ChatAnalysisReportRepository", _FakeRepo)
        _, content_b64 = await export_mod.export_report_module(AsyncMock(), report_month="2026-08", module="timeout")
        rows = list(load_workbook(BytesIO(base64.b64decode(content_b64))).active.iter_rows(values_only=True))
        assert len(rows) == 2  # 表头 + 脏数据行正常写出
