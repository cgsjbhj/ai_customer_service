#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_knowledge_rag.py
# @Author: 金松
# @Date: 2026/7/25
# @Desc: RAG 端到端集成测试 — 验证知识检索 + LLM 生成闭环 (mock 外部依赖, 用 test PG)

from contextlib import asynccontextmanager
from time import time
from typing import Any, AsyncGenerator, List
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.customer_service.graph import build_graph

# ── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture
async def knowledge_records(db_session: AsyncSession) -> List[Any]:
    """插入 3 条测试 Knowledge 记录 (status=1, 相同 knowledge_base_id).

    :param db_session: 事务级回滚的测试 DB session
    :return: 插入的 Knowledge 实例列表
    """
    from app.models.knowledge import Knowledge

    items = [
        ("采购入库流程", "采购入库需要先登录系统录入入库单", "采购入库操作流程说明"),
        ("退货退款政策", "退货需在7天内申请并提供订单号", "退货退款说明文档"),
        ("商品上架指南", "商品上架需填写商品信息并提交审核", "商品上架操作步骤"),
    ]

    base_ts = int(time() * 1000)
    records = []
    for i, (question, answer, original_text) in enumerate(items):
        k = Knowledge(
            file_name="test_rag.txt",
            line_number=i + 1,
            uploader="test_rag",
            upload_time=base_ts + i,
            last_modified_time=base_ts + i,
            upload_source=1,
            file_type="txt",
            knowledge_base_id="test-kb-rag",
            content_md5=f"rag-test-md5-{i}",
            business_module="test",
            status=1,
            original_text=original_text,
            answer=answer,
            question=question,
            content_size=len(original_text),
        )
        db_session.add(k)
        records.append(k)

    await db_session.flush()
    return records


# ── Helpers ───────────────────────────────────────────────────────


def _mock_scored_point(id_: int, score: float = 0.9) -> MagicMock:
    """构造 mock Qdrant ScoredPoint (只暴露 .id / .score).

    :param id_: point id (对应 Knowledge.id)
    :param score: 相似度分数
    :return: MagicMock 模拟 ScoredPoint
    """
    p = MagicMock()
    p.id = id_
    p.score = score
    return p


def _patch_async_session(db_session: AsyncSession, monkeypatch: Any) -> None:
    """patch retrieve_node 的 AsyncSessionLocal 返回测试 session.

    用 @asynccontextmanager 避免 __aexit__ 意外 close 测试 session。

    :param db_session: 测试 DB session
    :param monkeypatch: pytest monkeypatch fixture
    """
    from app.agents.customer_service import nodes as nodes_module

    @asynccontextmanager
    async def _session_wrapper() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    monkeypatch.setattr(nodes_module, "AsyncSessionLocal", _session_wrapper)


def _setup_standard_mocks(
    db_session: AsyncSession,
    monkeypatch: Any,
    qdrant_hits: List[MagicMock],
    llm_response: str = "mock LLM 回复",
) -> MagicMock:
    """统一设置 embed / dense_search / LLM / AsyncSessionLocal 四个 mock 点.

    :param db_session: 测试 DB session (传给 _patch_async_session)
    :param monkeypatch: pytest monkeypatch fixture
    :param qdrant_hits: mock dense_search 的命中列表 (MagicMock 含 id/score)
    :param llm_response: mock LLM 返回的文本
    :return: mock LLM 对象 (可进一步断言 call_args)
    """
    # 1. embed_text (async) → 固定 1024 维向量
    monkeypatch.setattr(
        "app.services.retrieval_service.embed_text",
        AsyncMock(return_value=[0.1] * 1024),
    )

    # 2. dense_search (async) → 固定命中 ids/scores
    hit_pairs = [(p.id, p.score) for p in qdrant_hits]

    monkeypatch.setattr(
        "app.services.retrieval_service.dense_search",
        AsyncMock(return_value=hit_pairs),
    )

    # 3. get_llm → mock_llm (ainvoke 返回固定 AIMessage)
    # 注意: nodes.py 已 from app.agents.llm import get_llm, 必须 patche nodes 引用
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content=llm_response))
    monkeypatch.setattr("app.agents.customer_service.nodes.get_llm", lambda: mock_llm)

    # 4. AsyncSessionLocal → 测试 db_session
    _patch_async_session(db_session, monkeypatch)

    return mock_llm


# ── Tests ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_rag_hit_scenario(
    db_session: AsyncSession,
    knowledge_records: List[Any],
    monkeypatch: Any,
) -> None:
    """8.1 命中场景: mock qdrant 返回命中 → retrieved_context 非空 + LLM 含知识库指令.

    验证:
    - retrieved_context 包含 Knowledge[0] 的 question / answer
    - LLM 收到含【知识库】字样的 system prompt
    """
    query = "xyzabc123"
    hit_id = knowledge_records[0].id

    mock_llm = _setup_standard_mocks(
        db_session,
        monkeypatch,
        qdrant_hits=[_mock_scored_point(hit_id, 0.9)],
        llm_response="根据知识库信息，采购入库流程如下...",
    )

    graph = build_graph()
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content=query)],
            "session_id": "t",
            "agent_id": "customer_service",
            "user_id": 1,
        }
    )

    # --- assert 1: retrieved_context 非空, 含预期内容 ---
    ctx: List[dict] = result.get("retrieved_context", [])
    assert ctx, "命中场景应返回非空 context"
    assert ctx[0]["question"] == "采购入库流程"
    assert ctx[0]["answer"] == "采购入库需要先登录系统录入入库单"

    # --- assert 2: LLM 被调用时 system prompt 含【知识库】 ---
    call_args = mock_llm.ainvoke.call_args
    assert call_args is not None, "LLM 应被调用"
    messages = call_args[0][0]  # 第一个位置参数: messages list
    system_msg = messages[0]
    assert "知识库" in system_msg.content, "命中时 system prompt 应注入【知识库】"


@pytest.mark.asyncio
async def test_rag_no_hit_degradation(
    db_session: AsyncSession,
    knowledge_records: List[Any],
    monkeypatch: Any,
) -> None:
    """8.2 未命中降级: qdrant + keyword 皆空 → retrieved_context 空 + LLM 降级语义.

    验证:
    - retrieved_context == []
    - LLM system prompt 含「暂未收录」「人工客服」降级提示
    """
    query = "zzzzz"

    mock_llm = _setup_standard_mocks(
        db_session,
        monkeypatch,
        qdrant_hits=[],
        llm_response="抱歉，暂未收录该问题，建议联系人工客服。",
    )

    graph = build_graph()
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content=query)],
            "session_id": "t",
            "agent_id": "customer_service",
            "user_id": 1,
        }
    )

    # --- assert 1: retrieved_context 为空 ---
    ctx: List[dict] = result.get("retrieved_context", [])
    assert ctx == [], "未命中场景应返回空 context"

    # --- assert 2: LLM system prompt 含降级语义 ---
    call_args = mock_llm.ainvoke.call_args
    assert call_args is not None, "LLM 应被调用"
    messages = call_args[0][0]
    system_msg = messages[0]
    assert "暂未收录" in system_msg.content, "未命中时 system prompt 应含「暂未收录」"
    assert "人工客服" in system_msg.content, "未命中时 system prompt 应含「人工客服」"


@pytest.mark.asyncio
async def test_rag_threshold_filter(
    db_session: AsyncSession,
    knowledge_records: List[Any],
    monkeypatch: Any,
) -> None:
    """8.3 阈值过滤: RAG_SCORE_THRESHOLD=0.95 → 原本命中的结果被过滤 → retrieved_context 空.

    原本命中 dense-only (fused = RAG_DENSE_WEIGHT * 1.0 = 0.6),
    阈值提高到 0.95 后应被过滤。
    """
    from app.core.config import settings

    query = "xyzabc123"
    hit_id = knowledge_records[0].id

    # 先将阈值提到极高
    monkeypatch.setattr(settings, "RAG_SCORE_THRESHOLD", 0.95)

    _setup_standard_mocks(
        db_session,
        monkeypatch,
        qdrant_hits=[_mock_scored_point(hit_id, 0.9)],
        llm_response="抱歉，未找到相关结果。",
    )

    graph = build_graph()
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content=query)],
            "session_id": "t",
            "agent_id": "customer_service",
            "user_id": 1,
        }
    )

    # --- assert: retrieved_context 应为空 (阈值过滤) ---
    ctx: List[dict] = result.get("retrieved_context", [])
    assert ctx == [], f"阈值 0.95 应过滤掉 fused=0.6 的结果, 实际得到 {len(ctx)} 条: {ctx}"
