#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_retrieval_service.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: retrieval_service 单元测试
#
# 覆盖：
#   _minmax_normalize: 空/单元素/全同分/正常归一化
#   fuse:            id 重叠/单路/same 分/阈值/topK/空
#   keyword_search:   OR ILIKE SQL 构造与打分、空 token
#   hybrid_search:    端到端: 命中/空结果/悬空 point 防御

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings
from app.services.retrieval_service import (
    _minmax_normalize,
    fuse,
    hybrid_search,
    keyword_search,
)


# ============================================================
# _minmax_normalize
# ============================================================
class TestMinmaxNormalize:
    """_minmax_normalize 边界与正常归一化"""

    def test_empty(self) -> None:
        """空列表返回 []"""
        assert _minmax_normalize([]) == []

    def test_single_element(self) -> None:
        """单元素返回 [1.0]"""
        assert _minmax_normalize([0.5]) == [1.0]

    def test_all_same_score(self) -> None:
        """全同分返回 [1.0]*n（禁止除零）"""
        assert _minmax_normalize([0.3, 0.3, 0.3]) == [1.0, 1.0, 1.0]

    def test_normal(self) -> None:
        """正常归一化到 [0,1]"""
        result = _minmax_normalize([0.1, 0.3, 0.5])
        assert result[0] == 0.0
        assert result[1] == pytest.approx(0.5)
        assert result[2] == 1.0

    def test_normal_single_bounds(self) -> None:
        """两个元素归一化"""
        result = _minmax_normalize([0.0, 1.0])
        assert result == [0.0, 1.0]

    def test_negative_values(self) -> None:
        """含负值仍正确归一化"""
        result = _minmax_normalize([-1.0, 0.0, 1.0])
        assert result == [0.0, 0.5, 1.0]


# ============================================================
# fuse
# ============================================================
class TestFuse:
    """fuse 加权融合边界"""

    def test_overlapping_ids(self) -> None:
        """两路 id 部分重叠 -> 重叠 id 加权=0.6*dense+0.4*keyword"""
        dense = [(1, 0.9), (2, 0.7), (3, 0.5)]
        keyword = [(2, 0.8), (3, 0.6), (4, 0.4)]
        result = fuse(dense, keyword)
        # dense norm: [0.9, 0.7, 0.5] -> min=0.5,max=0.9 -> [1.0, 0.5, 0.0]
        # keyword norm: [0.8, 0.6, 0.4] -> min=0.4,max=0.8 -> [1.0, 0.5, 0.0]
        # id1: 0.6*1.0 = 0.6; id2: 0.6*0.5+0.4*1.0 = 0.7; id3: 0.6*0.0+0.4*0.5 = 0.2(fail); id4: 0.4*0.0 = 0.0(fail)
        assert result == [(2, 0.7), (1, 0.6)]

    def test_single_list_one_item(self) -> None:
        """单路仅 1 条 -> 归一化 1.0 -> 0.6*1.0 = 0.6"""
        result = fuse([(1, 0.8)], [])
        assert result == [(1, 0.6)]

    def test_all_same_score(self) -> None:
        """全同分不除零，融合 score=1.0*weight"""
        dense = [(1, 0.5), (2, 0.5)]
        keyword = [(1, 0.5), (3, 0.5)]
        result = fuse(dense, keyword)
        # 归一化后全部 1.0，id1: 0.6+0.4=1.0; id2: 0.6; id3: 0.4
        assert result == [(1, 1.0), (2, 0.6), (3, 0.4)]

    def test_threshold_filtering(self) -> None:
        """构造低于阈值 0.4 的 item 被丢弃"""
        dense = [(1, 0.1), (2, 0.9)]
        # dense norm: [0.0, 1.0]; id1=0.0 (fail), id2=0.6 (pass)
        result = fuse(dense, [])
        assert result == [(2, 0.6)]

    def test_topk_truncation(self) -> None:
        """超过 RAG_TOP_K 条时截断"""
        dense = [(1, 0.5), (2, 0.5), (3, 0.5), (4, 0.5), (5, 0.5)]
        # 全同分 -> 全 1.0 -> 每 id 0.6*1.0=0.6, 全过阈值 -> top3
        result = fuse(dense, [])
        assert len(result) == settings.RAG_TOP_K
        ids = [hid for hid, _ in result]
        assert ids == [1, 2, 3]

    def test_both_empty(self) -> None:
        """两路均为空 -> []"""
        assert fuse([], []) == []

    def test_only_keyword_route(self) -> None:
        """仅 keyword 路有结果，dense 空"""
        result = fuse([], [(1, 0.8)])
        # keyword norm: [0.8] -> [1.0]; id1: 0.4*1.0 = 0.4
        assert result == [(1, 0.4)]

    def test_fuse_single_keyword_overlap(self) -> None:
        """两路完全重叠同 id，score 加和"""
        dense = [(1, 0.9)]
        keyword = [(1, 0.8)]
        result = fuse(dense, keyword)
        # dense norm: [1.0]; keyword norm: [1.0]; id1: 0.6+0.4 = 1.0
        assert result == [(1, 1.0)]


# ============================================================
# keyword_search
# ============================================================
class TestKeywordSearch:
    """keyword_search: OR ILIKE SQL 构造、打分"""

    @patch("app.services.retrieval_service.tokenize")
    async def test_empty_tokens(self, mock_tokenize: MagicMock) -> None:
        """空 token -> [] 且不调 db.execute"""
        mock_tokenize.return_value = []
        mock_db = AsyncMock()
        mock_db.execute = MagicMock()  # 防意外调用
        result = await keyword_search(mock_db, "ab", 10)
        assert result == []
        mock_db.execute.assert_not_called()

    @patch("app.services.retrieval_service.tokenize")
    async def test_scoring(self, mock_tokenize: MagicMock) -> None:
        """打分正确：命中 token 数 / 总 token 数"""
        mock_tokenize.return_value = ["token1", "token2"]

        row1 = MagicMock(id=1, question="token1 hello", original_text="some text")
        row2 = MagicMock(id=2, question="no match", original_text="no match here")
        row3 = MagicMock(id=3, question="token1 token2 both", original_text="matches all")

        mock_result = MagicMock()
        mock_result.all.return_value = [row1, row2, row3]

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await keyword_search(mock_db, "test query", 10)
        # row1: "token1" in question -> 1/2 = 0.5
        # row2: no match -> 0/2 = 0.0
        # row3: "token1" and "token2" in question -> 2/2 = 1.0
        # sorted desc: [(3, 1.0), (1, 0.5), (2, 0.0)]
        assert result == [(3, 1.0), (1, 0.5), (2, 0.0)]
        mock_db.execute.assert_called_once()

    @patch("app.services.retrieval_service.tokenize")
    async def test_original_text_match(self, mock_tokenize: MagicMock) -> None:
        """original_text 也可匹配"""
        mock_tokenize.return_value = ["keyword"]
        row = MagicMock(id=10, question="some question", original_text="keyword appears here")
        mock_result = MagicMock()
        mock_result.all.return_value = [row]

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await keyword_search(mock_db, "keyword", 10)
        assert result == [(10, 1.0)]

    @patch("app.services.retrieval_service.tokenize")
    async def test_limit_enforced(self, mock_tokenize: MagicMock) -> None:
        """返回条数受 limit 限制"""
        mock_tokenize.return_value = ["t"]
        rows = [MagicMock(id=i, question="t", original_text="") for i in range(20)]
        mock_result = MagicMock()
        mock_result.all.return_value = rows

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await keyword_search(mock_db, "test", 5)
        assert len(result) == 5


# ============================================================
# hybrid_search
# ============================================================
class TestHybridSearch:
    """hybrid_search 端到端编排"""

    @patch("app.services.retrieval_service.asyncio.create_task")
    @patch("app.services.retrieval_service.KnowledgeRepository")
    @patch("app.services.retrieval_service.keyword_search")
    @patch("app.services.retrieval_service.dense_search")
    @patch("app.services.retrieval_service.embed_text")
    async def test_happy_path(
        self,
        mock_embed_text: MagicMock,
        mock_dense_search: MagicMock,
        mock_keyword_search: MagicMock,
        mock_knowledge_repo_cls: MagicMock,
        mock_create_task: MagicMock,
    ) -> None:
        """正常检索流程 -> 返回 context 列表"""
        # --- given ---
        mock_embed_text.return_value = [0.1] * 1024

        # dense: id1=0.9, id2=0.7; keyword: id1=0.7, id3=0.5
        # fuse: dense norm -> [1.0, 0.0]; keyword norm -> [1.0, 0.0]
        #   id1: 0.6*1.0 + 0.4*1.0 = 1.0  (pass)
        #   id2: 0.6*0.0 = 0.0 (fail)
        #   id3: 0.4*0.0 = 0.0 (fail)
        # fused -> [(1, 1.0)]
        mock_dense_search.return_value = [(1, 0.9), (2, 0.7)]
        mock_keyword_search.return_value = [(1, 0.7), (3, 0.5)]

        record1 = MagicMock(id=1, question="问题1", answer="答案1")
        mock_repo = MagicMock()
        mock_repo.batch_get_active_by_ids = AsyncMock(return_value=[record1])
        mock_knowledge_repo_cls.return_value = mock_repo

        # --- when ---
        mock_db = MagicMock()
        result = await hybrid_search(mock_db, "测试查询")

        # --- then ---
        expected = [
            {"question": "问题1", "answer": "答案1", "score": 1.0},
        ]
        assert result == expected
        mock_create_task.assert_called_once()

    @patch("app.services.retrieval_service.asyncio.create_task")
    @patch("app.services.retrieval_service.KnowledgeRepository")
    @patch("app.services.retrieval_service.keyword_search")
    @patch("app.services.retrieval_service.dense_search")
    @patch("app.services.retrieval_service.embed_text")
    async def test_empty_result(
        self,
        mock_embed_text: MagicMock,
        mock_dense_search: MagicMock,
        mock_keyword_search: MagicMock,
        mock_knowledge_repo_cls: MagicMock,
        mock_create_task: MagicMock,
    ) -> None:
        """两路召回均为空 -> []，不触发 recall 回写"""
        mock_embed_text.return_value = [0.1] * 1024
        mock_dense_search.return_value = []
        mock_keyword_search.return_value = []

        mock_db = MagicMock()
        result = await hybrid_search(mock_db, "不存在的内容")

        assert result == []
        mock_create_task.assert_not_called()

    @patch("app.services.retrieval_service.asyncio.create_task")
    @patch("app.services.retrieval_service.KnowledgeRepository")
    @patch("app.services.retrieval_service.keyword_search")
    @patch("app.services.retrieval_service.dense_search")
    @patch("app.services.retrieval_service.embed_text")
    async def test_dangling_point(
        self,
        mock_embed_text: MagicMock,
        mock_dense_search: MagicMock,
        mock_keyword_search: MagicMock,
        mock_knowledge_repo_cls: MagicMock,
        mock_create_task: MagicMock,
    ) -> None:
        """悬空 point 防御：PG 回查 None 时跳过"""
        mock_embed_text.return_value = [0.1] * 1024

        # 全同分 -> 全 1.0 -> 0.6*1.0=0.6 全部通过
        mock_dense_search.return_value = [(1, 0.5), (2, 0.5), (3, 0.5), (4, 0.5)]
        mock_keyword_search.return_value = []

        # batch_get_active_by_ids 返回 3 条（id3 悬空）
        record1 = MagicMock(id=1, question="Q1", answer="A1")
        record2 = MagicMock(id=2, question="Q2", answer="A2")
        record4 = MagicMock(id=4, question="Q4", answer="A4")
        mock_repo = MagicMock()
        mock_repo.batch_get_active_by_ids = AsyncMock(return_value=[record1, record2, record4])
        mock_knowledge_repo_cls.return_value = mock_repo

        # fused -> top3 = [(1, 0.6), (2, 0.6), (3, 0.6)]
        # batch_get_active_by_ids([1,2,3]) 返回 4 条但没有 3
        # id3 被跳过 -> result 只有 2 条
        mock_db = MagicMock()
        result = await hybrid_search(mock_db, "测试")

        # id4 虽然 PG 有但不在 fused 里，所以不出现；fused 中的 id3 被跳过
        assert len(result) == 2
        assert result[0]["question"] == "Q1"
        assert result[1]["question"] == "Q2"
        mock_create_task.assert_called_once()

    @patch("app.services.retrieval_service.asyncio.create_task")
    @patch("app.services.retrieval_service.KnowledgeRepository")
    @patch("app.services.retrieval_service.keyword_search")
    @patch("app.services.retrieval_service.dense_search")
    @patch("app.services.retrieval_service.embed_text")
    async def test_dangling_all_dropped(
        self,
        mock_embed_text: MagicMock,
        mock_dense_search: MagicMock,
        mock_keyword_search: MagicMock,
        mock_knowledge_repo_cls: MagicMock,
        mock_create_task: MagicMock,
    ) -> None:
        """所有 fused id 均为悬空 -> 返回 []，不触发 recall"""
        mock_embed_text.return_value = [0.1] * 1024
        mock_dense_search.return_value = [(1, 0.5)]
        mock_keyword_search.return_value = []

        mock_repo = MagicMock()
        mock_repo.batch_get_active_by_ids = AsyncMock(return_value=[])
        mock_knowledge_repo_cls.return_value = mock_repo

        mock_db = MagicMock()
        result = await hybrid_search(mock_db, "test")

        assert result == []
        mock_create_task.assert_not_called()


# ============================================================
# dense_search
# ============================================================
class TestDenseSearch:
    """dense_search 真实调用 AsyncQdrantClient.query_points (堵 mock 盲区, 防 async API 误用)"""

    @patch("app.services.retrieval_service.get_qdrant_client", new_callable=AsyncMock)
    async def test_uses_query_points_returns_id_score(self, mock_get_client: AsyncMock) -> None:
        """
        dense_search 调用 query_points (非已移除的 search), 返回 [(id, score)]

        :param mock_get_client: 替换 get_qdrant_client 返回 mock async client
        :type mock_get_client: AsyncMock
        :return: None
        :rtype: None
        """
        from types import SimpleNamespace

        from app.services.retrieval_service import dense_search

        mock_qc = AsyncMock()
        mock_qc.query_points = AsyncMock(
            return_value=SimpleNamespace(
                points=[
                    SimpleNamespace(id=10, score=0.9),
                    SimpleNamespace(id=20, score=0.5),
                ]
            )
        )
        mock_get_client.return_value = mock_qc

        result = await dense_search([0.1] * 1024, limit=5)

        assert result == [(10, 0.9), (20, 0.5)]
        mock_qc.query_points.assert_awaited_once()
        # 关键断言: 不调用已移除的 search (AsyncQdrantClient 1.18 无 search 属性)
        mock_qc.search.assert_not_called()
