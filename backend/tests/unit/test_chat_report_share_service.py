#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_report_share_service.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 聊天分析报告分享服务单测 — 渲染上下文组装、签发/复用（页面 URL）、失效清理、企微推送（mock Redis/COS/企微）

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.exceptions import AppException
from app.services.chat_report_share_service import (
    _RENDER_VERSION,
    ChatReportShareService,
    build_aggregate_push_content,
)

_MOD = "app.services.chat_report_share_service"

_BASE_URL = "https://gmcs.example.com"
_COS_URL = "https://bk.cos.ap-gz.myqcloud.com/ai-customer-service/chat-analysis-report/2026-08-25/md5-x.html"

_TIMEOUT_EVENT = SimpleNamespace(
    roomid="r1",
    room_name="观麦1群",
    customer_wx_user_id="c1",
    customer_name="张三",
    question_content="怎么下单",
    question_msgtime=1756080000000,
    reply_duration_seconds=960,
    responder_type=2,
    staff_name="李四",
    is_timeout=True,
)


def _make_settings(base_url: str = _BASE_URL):
    """构造带分享配置的 fake settings。"""
    return SimpleNamespace(REPORT_SHARE_TOKEN_TTL_DAYS=30, REPORT_SHARE_PAGE_BASE_URL=base_url)


def _make_redis(get_side_effect=None):
    """构造 Redis mock：get 走 side_effect，set 为 AsyncMock，get_conn 返回带 delete 的连接。"""
    conn = SimpleNamespace(delete=AsyncMock())
    redis = SimpleNamespace()
    redis.get = AsyncMock(side_effect=get_side_effect or (lambda key: None))
    redis.set = AsyncMock()
    redis.get_conn = AsyncMock(return_value=conn)
    redis.conn = conn
    return redis


def _succeeded_report():
    """构造已成功报告的 fake ORM（结构化 JSON 齐备）。"""
    return SimpleNamespace(
        status="succeeded",
        report_date=date(2026, 8, 24),
        time_slot="day",
        overview_json={"timeout_count": 1, "unanswered_count": 1, "total_turns": 10},
        staff_snapshot_json={
            "exclusive": {"departments": []},
            "shared": {"individual_contrib": []},
        },
        behavior_analysis_json={"customer_message_count": 100},
        requirement_analysis_json={
            "groups": [
                {
                    "group_name": "AI组",
                    "items": [
                        {
                            "issue_summary": "下单后状态不自动流转",
                            "requirement": "订单保存后按规则自动流转",
                            "priority": "P1",
                            "module": "订单",
                            "customers": [
                                {
                                    "customer_wx_user_id": "c1",
                                    "customer_name": "张三",
                                    "roomid": "r1",
                                    "room_name": "观麦1群",
                                }
                            ],
                        }
                    ],
                }
            ],
            "summary": {"group_count": 1, "item_count": 1, "p1_count": 1, "customer_count": 1},
        },
        service_quality_json={"resolution_rate": 0.5},
        product_issues_json={"items": []},
        demand_analysis_json=None,
        minutes_json=None,
    )


def _make_service(redis, report=None, file_record_id=123, access_url=None):
    """构造 ChatReportShareService，注入 mock 的 db/redis/COS/repository/settings。"""
    db = AsyncMock()
    service = ChatReportShareService(db)
    service.report_repo = SimpleNamespace(
        get_by_date_and_slot=AsyncMock(return_value=report),
        list_all_timeout_conversations=AsyncMock(return_value=[_TIMEOUT_EVENT]),
        list_all_timeout_conversations_range=AsyncMock(return_value=[_TIMEOUT_EVENT]),
        get_group_reply_stats=AsyncMock(
            return_value=[
                {
                    "responder_wx_user_id": "wx1",
                    "staff_name": "王五",
                    "replied_room_count": 3,
                    "message_count": 9,
                }
            ]
        ),
        aggregate_customer_volume=AsyncMock(
            return_value=[{"customer_wx_user_id": "c1", "customer_name": "张三", "turn_count": 5}]
        ),
    )
    service.file_record_repo = SimpleNamespace(
        insert=AsyncMock(return_value=SimpleNamespace(id=file_record_id)),
        decrement_ref_returning=AsyncMock(return_value=0),
    )
    uploader = SimpleNamespace(upload_bytes=AsyncMock(return_value=SimpleNamespace(access_url=access_url or _COS_URL)))
    patches = (
        patch(f"{_MOD}.get_redis_client", return_value=redis),
        patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
        patch(f"{_MOD}.get_settings", return_value=_make_settings()),
    )
    return service, db, uploader, patches


class TestBuildContext:
    """_build_share_context 上下文组装（空模块判定 + 超时会话投影）。"""

    async def test_context_modules_and_timeout_projection(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(_succeeded_report())

        assert context["report_date"] == "2026-08-24"
        assert context["slot_label"] == "白天(09:00-18:30)"
        modules = context["modules"]
        assert modules["overview"]["total_turns"] == 10
        assert modules["timeout"]["total"] == 1
        assert modules["timeout"]["items"][0]["room_name"] == "观麦1群"
        assert modules["timeout"]["items"][0].get("roomid") == "r1"
        assert modules["group_reply"][0]["staff_name"] == "王五"
        assert modules["volume"][0]["turn_count"] == 5
        # 需求分析清单与诉求内容分析并存：requirement 透传，demand 空结构按空模块省略
        assert modules["requirement"]["groups"][0]["group_name"] == "AI组"
        assert modules["demand"] is None

    async def test_demand_module_grouped_by_owner_department(self):
        """有 demand 数据时按负责人部门分组内嵌；月报不含该栏目。"""
        report = _succeeded_report()
        report.demand_analysis_json = {
            "topics": [{"topic": "物流", "count": 2, "sample_question": "何时发货", "evidence_message_ids": ["m1"]}],
            "demands": [
                {
                    "category": "consultation",
                    "title": "咨询A",
                    "detail": "d",
                    "customer_name": "张三",
                    "roomid": "r1",
                    "room_name": "观麦1群",
                    "evidence_message_ids": ["m1"],
                }
            ],
            "top_questions": [],
        }
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)

        async def fake_map(db, roomids):
            return {"r1": "AI组"}

        class _FakeDeptRepo:
            def __init__(self, db):
                pass

            async def list_active(self):
                return [SimpleNamespace(name="AI组")]

        with patches[0], patches[1], patches[2]:
            with (
                patch(f"{_MOD}.map_roomid_to_owner_departments", fake_map),
                patch(f"{_MOD}.DepartmentRepository", _FakeDeptRepo),
            ):
                context = await service._build_share_context(report)
        demand = context["modules"]["demand"]
        assert demand["groups"][0]["group_name"] == "AI组"
        assert demand["groups"][0]["items"][0]["category_label"] == "咨询"
        assert demand["summary"]["item_count"] == 1
        assert demand["topics"][0]["topic"] == "物流"

        # 月报：LLM 栏目不挂载
        month_report = self._month_report_like(report)
        with patches[0], patches[1], patches[2]:
            with (
                patch(f"{_MOD}.map_roomid_to_owner_departments", fake_map),
                patch(f"{_MOD}.DepartmentRepository", _FakeDeptRepo),
            ):
                month_context = await service._build_share_context(month_report)
        assert month_context["modules"]["demand"] is None

    @staticmethod
    def _month_report_like(report):
        """把日报 fake 复制为月报口径（月末 + month 槽）。"""
        month_report = _succeeded_report()
        month_report.report_date = date(2026, 8, 31)
        month_report.time_slot = "month"
        month_report.demand_analysis_json = report.demand_analysis_json
        month_report.requirement_analysis_json = None
        return month_report

    async def test_empty_requirement_groups_omitted(self):
        # 需求清单空分组（LLM 关闭/降级）按空模块省略，分享页不渲染该栏目
        report = _succeeded_report()
        report.requirement_analysis_json = {
            "groups": [],
            "summary": {"group_count": 0, "item_count": 0, "p1_count": 0, "customer_count": 0},
        }
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(report)
        assert context["modules"]["requirement"] is None

    async def test_no_timeout_signal_omits_timeout_module(self):
        report = _succeeded_report()
        report.overview_json = {"timeout_count": 0, "unanswered_count": 0}
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(report)
        service.report_repo.list_all_timeout_conversations.assert_not_awaited()
        assert context["modules"]["timeout"] is None

    async def test_staff_without_data_is_none(self):
        report = _succeeded_report()
        report.staff_snapshot_json = {
            "exclusive": {"departments": []},
            "shared": {"individual_contrib": []},
        }
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(report)
        assert context["modules"]["staff"] is None


class TestBuildMonthContext:
    """月报（month 槽）分享上下文：月区间 + day 槽清单、口径说明、空清单省略。"""

    @staticmethod
    def _month_report() -> SimpleNamespace:
        """构造已成功月报 fake ORM（report_date=月末，time_slot=month）。"""
        report = _succeeded_report()
        report.report_date = date(2026, 8, 31)
        report.time_slot = "month"
        # KPI 有超时信号也不影响 month 分支（清单以区间查询结果为准）
        report.overview_json = {"timeout_count": 3, "unanswered_count": 0, "total_turns": 50}
        return report

    async def test_month_context_uses_range_day_query_with_scope_note(self):
        report = self._month_report()
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(report)

        service.report_repo.list_all_timeout_conversations.assert_not_awaited()  # 不再按 month 槽单日查询
        service.report_repo.list_all_timeout_conversations_range.assert_awaited_once_with(
            date(2026, 8, 1), date(2026, 8, 31), ("day",)
        )
        timeout = context["modules"]["timeout"]
        assert timeout["total"] == 1
        assert timeout["items"][0]["room_name"] == "观麦1群"
        assert timeout["scope_note"] == "仅统计白天(09:00-18:30)时段"

    async def test_month_context_empty_range_omits_timeout_module(self):
        report = self._month_report()
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=report)
        service.report_repo.list_all_timeout_conversations_range = AsyncMock(return_value=[])
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(report)
        assert context["modules"]["timeout"] is None

    async def test_daily_report_context_has_no_scope_note(self):
        """日报（day 槽）清单模块不带口径说明，行为不变。"""
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1], patches[2]:
            context = await service._build_share_context(_succeeded_report())
        timeout = context["modules"]["timeout"]
        assert timeout is not None
        assert "scope_note" not in timeout
        service.report_repo.list_all_timeout_conversations_range.assert_not_awaited()


def test_render_version_bumped_for_leftnav_redesign():
    """渲染版本随分享页重设计升版（旧分享链接自动失效重渲染）：
    v9=新增「实施/回访纪要」栏目（指标卡+提交情况汇总条+卡片流）；
    v10=纪要栏目按实施组分块折叠（默认首组展开）+ 类型/关键字筛选。"""
    assert _RENDER_VERSION == 10


class TestCreateOrReuse:
    """create_or_reuse 签发/复用。"""

    async def test_first_share_returns_page_url_and_uploads_html(self):
        redis = _make_redis()
        service, db, uploader, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1], patches[2]:
            share_url, reused = await service.create_or_reuse("2026-08-24", "day")

        assert reused is False
        assert share_url.startswith(f"{_BASE_URL}/share/report/")
        token = share_url.rsplit("/", 1)[-1]
        uploader.upload_bytes.assert_awaited_once()
        kwargs = uploader.upload_bytes.await_args.kwargs
        assert kwargs["module_name"] == "chat-analysis-report"
        assert kwargs["content_type"].startswith("text/html")
        assert kwargs["file_name"].startswith("chat_analysis_2026-08-24_day_")
        assert kwargs["file_name"].endswith(".html")
        assert token in kwargs["file_name"]

        fields = service.file_record_repo.insert.await_args.kwargs
        assert fields["ref_count"] == 1
        assert fields["upload_source"] == 3
        assert fields["upload_status"] == 3
        assert fields["file_type"] == "html"
        assert fields["business_module"] == "chat-analysis-report"
        assert fields["file_key"] == "ai-customer-service/chat-analysis-report/2026-08-25/md5-x.html"
        assert fields["download_url"] == _COS_URL
        db.commit.assert_awaited()

        # Redis 双向键均带 TTL 写入；payload share_url 为页面 URL、cos_key 为 COS 对象
        assert redis.set.await_count == 2
        written = {call.args[0]: call for call in redis.set.await_args_list}
        token_key = next(k for k in written if k.startswith("share:token:"))
        assert written["share:report:2026-08-24:day"].args[1] == token
        assert token_key == f"share:token:{token}"
        payload = json.loads(written[token_key].args[1])
        assert payload["file_record_id"] == 123
        assert payload["share_url"] == share_url
        assert payload["cos_key"] == fields["file_key"]
        assert payload["render_version"] == _RENDER_VERSION
        for call in written.values():
            assert call.kwargs["ex"] == 30 * 86400

    async def test_reuse_returns_cached_url_without_upload(self):
        cached = json.dumps(
            {
                "share_url": f"{_BASE_URL}/share/report/tok123",
                "file_record_id": 9,
                "render_version": _RENDER_VERSION,
            }
        )

        def _get(key):
            return {
                "share:report:2026-08-24:day": "tok123",
                "share:token:tok123": cached,
            }.get(key)

        redis = _make_redis(get_side_effect=_get)
        service, _, uploader, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1], patches[2]:
            share_url, reused = await service.create_or_reuse("2026-08-24", "day")

        assert (share_url, reused) == (f"{_BASE_URL}/share/report/tok123", True)
        uploader.upload_bytes.assert_not_awaited()
        service.report_repo.get_by_date_and_slot.assert_not_awaited()
        redis.set.assert_not_awaited()

    async def test_stale_render_version_invalidates_and_renders(self):
        """缓存渲染版本落后（渲染代码升级部署）：失效旧链接（清键+递减引用+物理清理）后重新渲染上传。"""
        cached = json.dumps(
            {
                "share_url": f"{_BASE_URL}/share/report/tok123",
                "file_record_id": 9,
                "render_version": 1,
            }
        )

        def _get(key):
            return {
                "share:report:2026-08-24:day": "tok123",
                "share:token:tok123": cached,
            }.get(key)

        redis = _make_redis(get_side_effect=_get)
        service, db, uploader, patches = _make_service(redis, report=_succeeded_report())
        cleanup = AsyncMock()
        with patches[0], patches[1], patches[2], patch(f"{_MOD}.cleanup_if_zero", new=cleanup):
            share_url, reused = await service.create_or_reuse("2026-08-24", "day")

        assert reused is False
        assert share_url.startswith(f"{_BASE_URL}/share/report/")
        assert not share_url.endswith("tok123")
        uploader.upload_bytes.assert_awaited_once()
        redis.conn.delete.assert_awaited_once_with("share:report:2026-08-24:day", "share:token:tok123")
        service.file_record_repo.decrement_ref_returning.assert_awaited_once_with(9)
        cleanup.assert_awaited_once_with(db, 9)
        written = {call.args[0]: call for call in redis.set.await_args_list}
        payload = json.loads(next(v for k, v in written.items() if k.startswith("share:token:")).args[1])
        assert payload["render_version"] == _RENDER_VERSION

    async def test_report_missing_raises_business_error(self):
        redis = _make_redis()
        service, _, uploader, patches = _make_service(redis, report=None)
        with patches[0], patches[1], patches[2], pytest.raises(AppException):
            await service.create_or_reuse("2026-08-24", "day")
        uploader.upload_bytes.assert_not_awaited()

    async def test_report_not_succeeded_raises(self):
        report = _succeeded_report()
        report.status = "failed"
        redis = _make_redis()
        service, _, uploader, patches = _make_service(redis, report=report)
        with patches[0], patches[1], patches[2], pytest.raises(AppException):
            await service.create_or_reuse("2026-08-24", "day")
        uploader.upload_bytes.assert_not_awaited()

    async def test_missing_base_url_raises_config_error(self):
        redis = _make_redis()
        service, _, uploader, patches = _make_service(redis, report=_succeeded_report())
        no_base = patch(f"{_MOD}.get_settings", return_value=_make_settings(base_url=""))
        with patches[0], patches[1], no_base, pytest.raises(AppException):
            await service.create_or_reuse("2026-08-24", "day")
        uploader.upload_bytes.assert_not_awaited()

    async def test_base_url_trailing_slash_normalized(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        trailing = patch(
            f"{_MOD}.get_settings",
            return_value=_make_settings(base_url=f"{_BASE_URL}/"),
        )
        with patches[0], patches[1], trailing:
            share_url, _ = await service.create_or_reuse("2026-08-24", "day")
        assert f"{_BASE_URL}//share" not in share_url
        assert share_url.startswith(f"{_BASE_URL}/share/report/")


class TestInvalidate:
    """invalidate 失效清理。"""

    async def test_existing_share_deleted_and_cleaned_up(self):
        cached = json.dumps({"file_record_id": 55, "cos_key": "k"})

        def _get(key):
            return {
                "share:report:2026-08-24:day": "tok",
                "share:token:tok": cached,
            }.get(key)

        redis = _make_redis(get_side_effect=_get)
        service, db, _, patches = _make_service(redis)
        cleanup = AsyncMock()
        with patches[0], patches[1], patches[2], patch(f"{_MOD}.cleanup_if_zero", new=cleanup):
            await service.invalidate("2026-08-24", "day")

        redis.conn.delete.assert_awaited_once_with("share:report:2026-08-24:day", "share:token:tok")
        service.file_record_repo.decrement_ref_returning.assert_awaited_once_with(55)
        db.commit.assert_awaited()
        cleanup.assert_awaited_once_with(db, 55)

    async def test_no_existing_share_is_noop(self):
        redis = _make_redis()
        service, db, _, patches = _make_service(redis)
        cleanup = AsyncMock()
        with patches[0], patches[1], patches[2], patch(f"{_MOD}.cleanup_if_zero", new=cleanup):
            await service.invalidate("2026-08-24", "day")

        redis.conn.delete.assert_not_awaited()
        service.file_record_repo.decrement_ref_returning.assert_not_awaited()
        cleanup.assert_not_awaited()

    async def test_failure_swallowed_with_warning(self):
        redis = _make_redis()
        redis.get = AsyncMock(side_effect=RuntimeError("redis down"))
        service, db, _, patches = _make_service(redis)
        with patches[0], patches[1], patches[2]:
            await service.invalidate("2026-08-24", "day")  # 不抛


class TestPush:
    """push 推送（发送环节走 report_push_service 统一出口，手动推送不受开关门控）。"""

    async def test_push_success_returns_url(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        push_outlet = AsyncMock(return_value=True)
        with patches[0], patches[1], patches[2], patch(f"{_MOD}.push_report_markdown", new=push_outlet):
            share_url = await service.push("2026-08-24", "day")

        assert share_url.startswith(f"{_BASE_URL}/share/report/")
        push_outlet.assert_awaited_once()
        assert push_outlet.await_args.kwargs["ignore_enabled"] is True  # 手动推送：显式动作不受自动推送开关拦截
        content = push_outlet.await_args.args[1]
        assert "2026-08-24" in content
        assert share_url in content

    async def test_push_failure_still_returns_url(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        push_outlet = AsyncMock(return_value=False)
        with patches[0], patches[1], patches[2], patch(f"{_MOD}.push_report_markdown", new=push_outlet):
            share_url = await service.push("2026-08-24", "day")

        assert share_url.startswith(f"{_BASE_URL}/share/report/")


class TestBuildAggregatePushContent:
    """多时段汇总推送内容构造（定时任务用）。"""

    def test_lines_per_slot(self):
        content = build_aggregate_push_content({"day": "https://a", "evening": "https://b"}, "2026-08-24")
        assert "2026-08-24" in content
        assert "[白天(09:00-18:30)报告](https://a)" in content
        assert "[晚间(18:30-24:00)报告](https://b)" in content


class TestBuildMonthlyPushContent:
    """月报推送内容构造（每月 1 号月报任务用）。"""

    def test_monthly_push_content(self):
        from app.services.chat_report_share_service import build_monthly_push_content

        content = build_monthly_push_content("https://share/m", 2026, 8)
        assert "聊天记录分析月报" in content
        assert "2026-08" in content
        assert "[点击查看完整月报](https://share/m)" in content
