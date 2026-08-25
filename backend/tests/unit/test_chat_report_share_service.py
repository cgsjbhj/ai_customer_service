#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_chat_report_share_service.py
# @Author: 万思磊
# @Date: 2026/8/25
# @Desc: 聊天分析报告分享服务单测 — HTML 渲染、签发/复用、失效清理、企微推送（mock Redis/COS/企微）

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.exceptions import AppException
from app.services.chat_report_share_service import (
    ChatReportShareService,
    build_aggregate_push_content,
    render_report_html,
)

_MOD = "app.services.chat_report_share_service"

_MD_SAMPLE = """# 聊天记录分析报告

## 一览

| 指标 | 数值 |
| --- | --- |
| 咨询会话 | 12 |

```text
code block
```
"""


def _make_redis(get_side_effect=None):
    """构造 Redis mock：get 走 side_effect，set 为 AsyncMock，get_conn 返回带 delete 的连接。"""
    conn = SimpleNamespace(delete=AsyncMock())
    redis = SimpleNamespace()
    redis.get = AsyncMock(side_effect=get_side_effect or (lambda key: None))
    redis.set = AsyncMock()
    redis.get_conn = AsyncMock(return_value=conn)
    redis.conn = conn
    return redis


def _make_service(redis, report=None, file_record_id=123, access_url=None):
    """构造 ChatReportShareService，注入 mock 的 db/redis/COS/repository。"""
    db = AsyncMock()
    service = ChatReportShareService(db)
    service.report_repo = SimpleNamespace(get_by_date_and_slot=AsyncMock(return_value=report))
    service.file_record_repo = SimpleNamespace(
        insert=AsyncMock(return_value=SimpleNamespace(id=file_record_id)),
        decrement_ref_returning=AsyncMock(return_value=0),
    )
    uploader = SimpleNamespace(
        upload_bytes=AsyncMock(
            return_value=SimpleNamespace(
                access_url=access_url
                or "https://bk.cos.ap-gz.myqcloud.com/ai-customer-service/chat-analysis-report/2026-08-25/md5-x.html"
            )
        )
    )
    patches = (
        patch(f"{_MOD}.get_redis_client", return_value=redis),
        patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
    )
    return service, db, uploader, patches


def _succeeded_report(markdown_text=_MD_SAMPLE):
    return SimpleNamespace(status="succeeded", report_markdown=markdown_text)


class TestRenderReportHtml:
    """render_report_html 渲染冒烟（任务 4.1）。"""

    def test_markdown_table_to_html_table(self):
        html_doc = render_report_html(_MD_SAMPLE, "标题")
        assert "<table>" in html_doc
        assert "<th>指标</th>" in html_doc
        assert "<td>咨询会话</td>" in html_doc

    def test_inline_css_and_charset(self):
        html_doc = render_report_html(_MD_SAMPLE, "标题")
        assert "<style>" in html_doc
        assert 'charset="utf-8"' in html_doc
        assert "<title>标题</title>" in html_doc

    def test_chinese_utf8_roundtrip(self):
        html_doc = render_report_html("## 员工时效分析\n\n中文内容正常", "聊天记录分析报告")
        assert "中文内容正常" in html_doc
        assert "员工时效分析" in html_doc

    def test_raw_html_escaped_against_xss(self):
        html_doc = render_report_html("客户消息: <script>alert(1)</script>", "t")
        assert "<script>alert(1)</script>" not in html_doc
        assert "&lt;script&gt;" in html_doc


class TestCreateOrReuse:
    """create_or_reuse 签发/复用（任务 4.2）。"""

    async def test_first_share_issues_new_token_uploads_and_records(self):
        redis = _make_redis()
        service, db, uploader, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1]:
            share_url, reused = await service.create_or_reuse("2026-08-24", "day")

        assert reused is False
        assert share_url.startswith("https://bk.cos.ap-gz.myqcloud.com/")
        uploader.upload_bytes.assert_awaited_once()
        kwargs = uploader.upload_bytes.await_args.kwargs
        assert kwargs["module_name"] == "chat-analysis-report"
        assert kwargs["content_type"].startswith("text/html")
        assert kwargs["file_name"].startswith("chat_analysis_2026-08-24_day_")
        assert kwargs["file_name"].endswith(".html")

        fields = service.file_record_repo.insert.await_args.kwargs
        assert fields["ref_count"] == 1
        assert fields["upload_source"] == 3
        assert fields["upload_status"] == 3
        assert fields["file_type"] == "html"
        assert fields["business_module"] == "chat-analysis-report"
        assert fields["file_key"] == "ai-customer-service/chat-analysis-report/2026-08-25/md5-x.html"
        db.commit.assert_awaited()

        # Redis 双向键均带 TTL 写入
        assert redis.set.await_count == 2
        written = {call.args[0]: call for call in redis.set.await_args_list}
        token_key = next(k for k in written if k.startswith("share:token:"))
        token = written["share:report:2026-08-24:day"].args[1]
        assert token_key == f"share:token:{token}"
        payload = json.loads(written[token_key].args[1])
        assert payload["file_record_id"] == 123
        assert payload["share_url"] == share_url
        assert payload["cos_key"] == fields["file_key"]
        for call in written.values():
            assert call.kwargs["ex"] == 30 * 86400

    async def test_reuse_returns_cached_url_without_upload(self):
        cached = json.dumps({"share_url": "https://bk.cos.ap-gz.myqcloud.com/k.html", "file_record_id": 9})

        def _get(key):
            return {"share:report:2026-08-24:day": "tok123", "share:token:tok123": cached}.get(key)

        redis = _make_redis(get_side_effect=_get)
        service, db, uploader, patches = _make_service(redis, report=_succeeded_report())
        with patches[0], patches[1]:
            share_url, reused = await service.create_or_reuse("2026-08-24", "day")

        assert (share_url, reused) == ("https://bk.cos.ap-gz.myqcloud.com/k.html", True)
        uploader.upload_bytes.assert_not_awaited()
        service.report_repo.get_by_date_and_slot.assert_not_awaited()
        redis.set.assert_not_awaited()

    async def test_report_missing_raises_business_error(self):
        redis = _make_redis()
        service, db, uploader, patches = _make_service(redis, report=None)
        with patches[0], patches[1], pytest.raises(AppException):
            await service.create_or_reuse("2026-08-24", "day")
        uploader.upload_bytes.assert_not_awaited()

    async def test_report_not_succeeded_or_empty_markdown_raises(self):
        for bad in (
            SimpleNamespace(status="failed", report_markdown=_MD_SAMPLE),
            SimpleNamespace(status="succeeded", report_markdown=""),
        ):
            redis = _make_redis()
            service, _, uploader, patches = _make_service(redis, report=bad)
            with patches[0], patches[1], pytest.raises(AppException):
                await service.create_or_reuse("2026-08-24", "day")
            uploader.upload_bytes.assert_not_awaited()


class TestInvalidate:
    """invalidate 失效清理（任务 4.3）。"""

    async def test_existing_share_deleted_and_cleaned_up(self):
        cached = json.dumps({"file_record_id": 55, "cos_key": "k"})

        def _get(key):
            return {"share:report:2026-08-24:day": "tok", "share:token:tok": cached}.get(key)

        redis = _make_redis(get_side_effect=_get)
        service, db, _, patches = _make_service(redis)
        cleanup = AsyncMock()
        with patches[0], patches[1], patch(f"{_MOD}.cleanup_if_zero", new=cleanup):
            await service.invalidate("2026-08-24", "day")

        redis.conn.delete.assert_awaited_once_with("share:report:2026-08-24:day", "share:token:tok")
        service.file_record_repo.decrement_ref_returning.assert_awaited_once_with(55)
        db.commit.assert_awaited()
        cleanup.assert_awaited_once_with(db, 55)

    async def test_no_existing_share_is_noop(self):
        redis = _make_redis()
        service, db, _, patches = _make_service(redis)
        cleanup = AsyncMock()
        with patches[0], patches[1], patch(f"{_MOD}.cleanup_if_zero", new=cleanup):
            await service.invalidate("2026-08-24", "day")

        redis.conn.delete.assert_not_awaited()
        service.file_record_repo.decrement_ref_returning.assert_not_awaited()
        cleanup.assert_not_awaited()

    async def test_failure_swallowed_with_warning(self):
        redis = _make_redis()
        redis.get = AsyncMock(side_effect=RuntimeError("redis down"))
        service, db, _, patches = _make_service(redis)
        with patches[0], patches[1]:
            await service.invalidate("2026-08-24", "day")  # 不抛


class TestPush:
    """push 推送（任务 4.4）。"""

    async def test_push_success_returns_url(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        send = AsyncMock(return_value=SimpleNamespace(ok=True, errmsg="ok"))
        with patches[0], patches[1], patch(f"{_MOD}.send_markdown_to_configured", new=send):
            share_url = await service.push("2026-08-24", "day")

        assert share_url.startswith("https://")
        send.assert_awaited_once()
        content = send.await_args.args[0]
        assert "2026-08-24" in content
        assert share_url in content

    async def test_push_failure_still_returns_url(self):
        redis = _make_redis()
        service, _, _, patches = _make_service(redis, report=_succeeded_report())
        send = AsyncMock(return_value=SimpleNamespace(ok=False, errmsg="network"))
        with patches[0], patches[1], patch(f"{_MOD}.send_markdown_to_configured", new=send):
            share_url = await service.push("2026-08-24", "day")

        assert share_url.startswith("https://")


class TestBuildAggregatePushContent:
    """多时段汇总推送内容构造（定时任务用）。"""

    def test_lines_per_slot(self):
        content = build_aggregate_push_content({"day": "https://a", "evening": "https://b"}, "2026-08-24")
        assert "2026-08-24" in content
        assert "[白天(09:00-18:30)报告](https://a)" in content
        assert "[晚间(18:30-24:00)报告](https://b)" in content
