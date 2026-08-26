#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_report_share_page.py
# @Author: 万思磊
# @Date: 2026/8/26
# @Desc: 报告分享页渲染接口集成测试 — 免登录 GET、有效 token 代理 COS HTML、失效/异常提示页

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

_MOD = "app.api.endpoints.report_share_page"

_HTML_BYTES = '<!DOCTYPE html><html lang="zh-CN"><body>聊天分析报告页面</body></html>'.encode("utf-8")


def _make_redis(cached_value):
    """构造带 get 的 fake RedisClient。"""
    return SimpleNamespace(get=AsyncMock(return_value=cached_value))


def _make_uploader(data=_HTML_BYTES, error=None):
    """构造 fake COS 上传器（含 download_bytes）。"""
    download = AsyncMock(side_effect=error) if error else AsyncMock(return_value=data)
    return SimpleNamespace(download_bytes=download)


class TestViewShareReport:
    """GET /share/report/{token} 免登录渲染。"""

    def test_valid_token_returns_html_without_login(self, client):
        cached = json.dumps({"cos_key": "ai-customer-service/chat-analysis-report/x.html", "share_url": "u"})
        redis = _make_redis(cached)
        uploader = _make_uploader()
        with (
            patch(f"{_MOD}.get_redis_client", return_value=redis),
            patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
        ):
            resp = client.get("/share/report/tok123")

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/html")
        assert resp.headers["cache-control"] == "no-cache"
        assert resp.content == _HTML_BYTES
        redis.get.assert_awaited_once_with("share:token:tok123")
        uploader.download_bytes.assert_awaited_once_with("ai-customer-service/chat-analysis-report/x.html")

    def test_unknown_token_returns_404_page(self, client):
        redis = _make_redis(None)
        uploader = _make_uploader()
        with (
            patch(f"{_MOD}.get_redis_client", return_value=redis),
            patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
        ):
            resp = client.get("/share/report/not-exist")

        assert resp.status_code == 404
        assert "链接已失效或过期" in resp.text
        uploader.download_bytes.assert_not_awaited()

    def test_payload_without_cos_key_returns_404(self, client):
        cached = json.dumps({"cos_key": "", "share_url": "u"})
        redis = _make_redis(cached)
        uploader = _make_uploader()
        with (
            patch(f"{_MOD}.get_redis_client", return_value=redis),
            patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
        ):
            resp = client.get("/share/report/tok456")

        assert resp.status_code == 404
        uploader.download_bytes.assert_not_awaited()

    def test_cos_failure_returns_500_page(self, client):
        cached = json.dumps({"cos_key": "k"})
        redis = _make_redis(cached)
        uploader = _make_uploader(error=RuntimeError("cos down"))
        with (
            patch(f"{_MOD}.get_redis_client", return_value=redis),
            patch(f"{_MOD}.get_cos_uploader", return_value=uploader),
        ):
            resp = client.get("/share/report/tok789")

        assert resp.status_code == 500
        assert "报告读取失败" in resp.text
