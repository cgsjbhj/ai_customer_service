#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_file_cleanup_task.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产兜底清理任务 cleanup_pending_file_records 单元测试 (全 mock, 不落库)

from unittest.mock import AsyncMock, MagicMock, patch

from scheduler.file_cleanup.cleanup_task import cleanup_pending_file_records


def _build_ctx(pending_ids, cleanup_side_effect=None):
    """
    构造任务依赖的 mock 环境

    :param pending_ids: list_pending_cleanup 返回的待清理记录 id 列表
    :type pending_ids: List[int]
    :param cleanup_side_effect: cleanup_if_zero 的 side_effect (None 表示全部成功)
    :type cleanup_side_effect: Optional[List]
    :return: (patch.multiple 上下文管理器, mock 引用字典)
    :rtype: Tuple[object, dict]
    """
    pending = [MagicMock(id=i) for i in pending_ids]

    repo = MagicMock()
    repo.list_pending_cleanup = AsyncMock(return_value=pending)

    db = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()

    session_cm = MagicMock()
    session_cm.__aenter__ = AsyncMock(return_value=db)
    session_cm.__aexit__ = AsyncMock(return_value=False)

    factory = MagicMock(return_value=session_cm)

    cleanup = AsyncMock(side_effect=cleanup_side_effect)

    patcher = patch.multiple(
        "scheduler.file_cleanup.cleanup_task",
        AsyncSessionLocal=factory,
        FileRecordRepository=MagicMock(return_value=repo),
        cleanup_if_zero=cleanup,
    )
    return patcher, {"db": db, "repo": repo, "cleanup": cleanup, "pending": pending}


class TestCleanupPendingFileRecords:
    """文件资产兜底清理任务分支覆盖"""

    async def test_1_success_cleans_all(self) -> None:
        """成功清理: 2 条 → cleanup_if_zero 逐条 await, 每条独立 commit"""
        patcher, mocks = _build_ctx([101, 102])

        with patcher:
            await cleanup_pending_file_records()

        cleanup = mocks["cleanup"]
        assert len(cleanup.await_args_list) == 2
        assert [call.args[1] for call in cleanup.await_args_list] == [101, 102]
        # 每条独立提交 (非循环外统一 commit)
        assert mocks["db"].commit.await_count == 2
        mocks["db"].rollback.assert_not_awaited()
        # threshold 必须是带 tzinfo 的 aware datetime (asyncpg 绑定 timestamptz 必需)
        threshold = mocks["repo"].list_pending_cleanup.await_args.args[0]
        assert threshold.tzinfo is not None

    async def test_2_single_failure_does_not_interrupt(self) -> None:
        """单条异常不中断: [失败, 成功] → 失败条 rollback, 成功条 commit"""
        patcher, mocks = _build_ctx([201, 202], cleanup_side_effect=[Exception("boom"), None])

        with patcher:
            await cleanup_pending_file_records()

        cleanup = mocks["cleanup"]
        assert len(cleanup.await_args_list) == 2
        assert [call.args[1] for call in cleanup.await_args_list] == [201, 202]
        # 失败条 rollback 清理失败事务, 成功条独立 commit
        mocks["db"].rollback.assert_awaited_once()
        assert mocks["db"].commit.await_count == 1

    async def test_3_empty_pending(self) -> None:
        """空列表: 不调 cleanup_if_zero, 也不 commit (循环外无统一 commit)"""
        patcher, mocks = _build_ctx([])

        with patcher:
            await cleanup_pending_file_records()

        mocks["cleanup"].assert_not_awaited()
        mocks["db"].commit.assert_not_awaited()

    async def test_4_middle_failure_preserves_prior_success(self) -> None:
        """[成功, 失败, 成功]: 中间失败 rollback 不连累首条已提交的清理 (回归保护)

        每条独立提交 → commit 次数 == 成功条数(2), rollback 次数 == 失败条数(1)。
        若退回"循环外统一 commit"模式, 中间 rollback 会丢首条清理 → commit 仅 1 次, 本断言失败。
        """
        patcher, mocks = _build_ctx([301, 302, 303], cleanup_side_effect=[None, Exception("boom"), None])

        with patcher:
            await cleanup_pending_file_records()

        cleanup = mocks["cleanup"]
        assert len(cleanup.await_args_list) == 3
        assert [call.args[1] for call in cleanup.await_args_list] == [301, 302, 303]
        assert mocks["db"].commit.await_count == 2  # 首条 + 末条
        mocks["db"].rollback.assert_awaited_once()  # 中间条
