#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_embedding_service.py
# @Author: 金松
# @Date: 2026/7/26
# @Desc: embedding_service 单元测试
#
# 覆盖:
#   embed_texts (async): 空列表/单条/正好 batch_size/超 batch_size 分批/大批量分批
#                        批内 index 乱序排序纠正/create 关键参数透传/某批失败异常上抛
#   模块级客户端配置锚定: timeout=30.0 / max_retries=2 (设计 D8 最坏 90s 上界, 支撑 QA 锁 TTL 180s)
#   全程 mock AsyncOpenAI 客户端, 不真实调用阿里百炼 API

from types import SimpleNamespace
from typing import List, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings
from app.services.embedding_service import embed_texts, get_embedding_client


def _make_response(vectors: List[List[float]]) -> SimpleNamespace:
    """
    构造 mock embeddings.create 返回值, .data[i] 含 .index/.embedding
    :param vectors: 本批向量列表 (按 index 升序标记)
    :type vectors: List[List[float]]
    :return: 模拟的 OpenAI Embedding响应对象
    :rtype: SimpleNamespace
    """
    return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=vec) for i, vec in enumerate(vectors)])


def _make_shuffled_response(items: List[Tuple[int, List[float]]]) -> SimpleNamespace:
    """
    构造 index 乱序的 mock 响应, 用于验证 embed_texts 的 sorted 纠正能力
    :param items: (index, embedding) 列表, index 可任意乱序
    :type items: List[Tuple[int, List[float]]]
    :return: 模拟的 OpenAI Embedding 响应对象
    :rtype: SimpleNamespace
    """
    return SimpleNamespace(data=[SimpleNamespace(index=idx, embedding=vec) for idx, vec in items])


class TestEmbedTexts:
    """embed_texts 异步分批向量化边界与正常路径"""

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_empty(self, mock_get_client: MagicMock) -> None:
        """空列表返回 [] 且不调用 API"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        assert await embed_texts([]) == []
        mock_client.embeddings.create.assert_not_called()

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_single(self, mock_get_client: MagicMock) -> None:
        """单条文本 -> create 调用 1 次, 返回 1 个向量"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_client.embeddings.create = AsyncMock(return_value=_make_response([[0.5]]))

        result = await embed_texts(["only"])

        assert mock_client.embeddings.create.call_count == 1
        assert result == [[0.5]]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_exact_batch_size_10(self, mock_get_client: MagicMock) -> None:
        """正好 10 条 -> 单批一次调用, input 长度 10"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_client.embeddings.create = AsyncMock(return_value=_make_response([[float(i)] for i in range(10)]))

        result = await embed_texts([f"t{i}" for i in range(10)])

        assert mock_client.embeddings.create.call_count == 1
        assert len(result) == 10
        assert result == [[float(i)] for i in range(10)]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_over_batch_size_11(self, mock_get_client: MagicMock) -> None:
        """11 条 -> 分 10+1 两批, 顺序与入参一致"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        captured_inputs: List[List[str]] = []

        async def fake_create(**kwargs: object) -> SimpleNamespace:
            batch_input = list(kwargs["input"])  # type: ignore[arg-type]
            captured_inputs.append(batch_input)
            batch_idx = len(captured_inputs) - 1
            # 每个向量标记 [批次*1000 + 批内序号], 用于校验顺序合并
            vecs = [[float(batch_idx * 1000 + i)] for i in range(len(batch_input))]
            return _make_response(vecs)

        mock_client.embeddings.create = AsyncMock(side_effect=fake_create)

        texts = [f"t{i}" for i in range(11)]
        result = await embed_texts(texts)

        # 分批大小正确: 10 + 1
        assert captured_inputs == [texts[:10], texts[10:]]
        assert mock_client.embeddings.create.call_count == 2
        # 结果顺序: 批0 的 0..9, 批1 的 1000
        assert len(result) == 11
        assert result[0] == [0.0]
        assert result[9] == [9.0]
        assert result[10] == [1000.0]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_large_batch_25(self, mock_get_client: MagicMock) -> None:
        """25 条 -> 分 10+10+5 三批, 结果 25 个且顺序正确"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        captured_sizes: List[int] = []

        async def fake_create(**kwargs: object) -> SimpleNamespace:
            batch_input = list(kwargs["input"])  # type: ignore[arg-type]
            captured_sizes.append(len(batch_input))
            batch_idx = len(captured_sizes) - 1
            vecs = [[float(batch_idx * 100 + i)] for i in range(len(batch_input))]
            return _make_response(vecs)

        mock_client.embeddings.create = AsyncMock(side_effect=fake_create)

        result = await embed_texts([f"t{i}" for i in range(25)])

        assert captured_sizes == [10, 10, 5]
        assert len(result) == 25
        # 批2 (idx=2) 第 0 个 -> 200.0
        assert result[20] == [200.0]
        assert result[24] == [204.0]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_order_restored_after_shuffled_index(self, mock_get_client: MagicMock) -> None:
        """单批内 API 返回 index 乱序时, sorted 纠正回输入顺序"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_client.embeddings.create = AsyncMock(
            return_value=_make_shuffled_response([(2, [0.2]), (0, [0.0]), (1, [0.1])])
        )

        result = await embed_texts(["a", "b", "c"])

        assert result == [[0.0], [0.1], [0.2]]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_create_kwargs_passed_through(self, mock_get_client: MagicMock) -> None:
        """create 收到正确的 model/dimensions/encoding_format/input"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_client.embeddings.create = AsyncMock(return_value=_make_response([[0.1]]))

        await embed_texts(["x"])

        call_kwargs = mock_client.embeddings.create.call_args.kwargs
        assert call_kwargs["model"] == settings.EMBEDDING_MODEL
        assert call_kwargs["dimensions"] == settings.EMBEDDING_DIMENSIONS
        assert call_kwargs["encoding_format"] == "float"
        assert call_kwargs["input"] == ["x"]

    @patch("app.services.embedding_service.get_embedding_client")
    async def test_batch_failure_propagates(self, mock_get_client: MagicMock) -> None:
        """某批 create 抛异常 -> embed_texts 原样上抛"""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_client.embeddings.create = AsyncMock(
            side_effect=[
                _make_response([[float(i)] for i in range(10)]),
                RuntimeError("api 500"),
            ]
        )

        with pytest.raises(RuntimeError, match="api 500"):
            await embed_texts([f"t{i}" for i in range(11)])
        assert mock_client.embeddings.create.call_count == 2


class TestEmbeddingClientConfig:
    """模块级 AsyncOpenAI 客户端配置锚定 (设计 D8): 30s 超时 x 2 重试 = 最坏 90s 上界"""

    def test_client_timeout_and_retries_pinned(self) -> None:
        """timeout 收紧为 30s、max_retries=2, 防止回归 SDK 默认 (600s x 重试) 卡死持锁临界区"""
        client = get_embedding_client()
        assert client.timeout == 30.0
        assert client.max_retries == 2
