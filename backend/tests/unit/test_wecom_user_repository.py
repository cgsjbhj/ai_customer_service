#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_wecom_user_repository.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: WecomExternalUserRepository 单元测试

from typing import Dict, List

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.wecom_user import WecomExternalUser
from app.repositories.wecom_user import WecomExternalUserRepository


@pytest.fixture
async def repo(db_session: AsyncSession) -> WecomExternalUserRepository:
    """提供 repository 实例"""
    return WecomExternalUserRepository(db_session)


@pytest.mark.usefixtures("db_session")
class TestBatchGetByWxUserIds:
    """batch_get_by_wx_user_ids 批量查询"""

    async def test_hit_all(self, repo: WecomExternalUserRepository) -> None:
        """全部命中时返回对应映射"""
        u1 = WecomExternalUser(wx_user_id="user_a", user_type=2, group_name="群1", name="用户A")
        u2 = WecomExternalUser(wx_user_id="user_b", user_type=3, group_name="群1", name="用户B")
        repo.db.add_all([u1, u2])
        await repo.db.flush()

        result = await repo.batch_get_by_wx_user_ids(["user_a", "user_b"])
        assert len(result) == 2
        assert result["user_a"].name == "用户A"
        assert result["user_b"].name == "用户B"

    async def test_partial_hit(self, repo: WecomExternalUserRepository) -> None:
        """部分命中时只返回存在的记录"""
        u1 = WecomExternalUser(wx_user_id="user_a", user_type=2, group_name="群1", name="用户A")
        repo.db.add(u1)
        await repo.db.flush()

        result = await repo.batch_get_by_wx_user_ids(["user_a", "nonexistent"])
        assert len(result) == 1
        assert "user_a" in result

    async def test_empty_list(self, repo: WecomExternalUserRepository) -> None:
        """空列表返回空字典"""
        result = await repo.batch_get_by_wx_user_ids([])
        assert result == {}

    async def test_logical_deleted_excluded(self, repo: WecomExternalUserRepository) -> None:
        """逻辑删除的记录不返回"""
        u1 = WecomExternalUser(
            wx_user_id="user_a",
            user_type=2,
            group_name="群1",
            name="用户A",
            is_deleted=1,
        )
        repo.db.add(u1)
        await repo.db.flush()

        result = await repo.batch_get_by_wx_user_ids(["user_a"])
        assert result == {}


@pytest.mark.usefixtures("db_session")
class TestBulkUpsertFromGroup:
    """bulk_upsert_from_group 整群入库"""

    async def test_member_type_1_to_employee(self, repo: WecomExternalUserRepository) -> None:
        """member.type=1（员工）映射为 user_type=2"""
        members = [
            {
                "userid": "staff_a",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "员工A",
            }
        ]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        assert "staff_a" in result
        assert result["staff_a"].user_type == 2  # 员工

    async def test_member_type_2_to_customer(self, repo: WecomExternalUserRepository) -> None:
        """member.type=2（客户）映射为 user_type=3"""
        members = [{"userid": "cust_a", "type": 2, "join_time": 1_700_000_000, "name": "客户A"}]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        assert "cust_a" in result
        assert result["cust_a"].user_type == 3  # 客户

    async def test_robot_priority(self, repo: WecomExternalUserRepository) -> None:
        """userid == target_userid 时 user_type=1（机器人）优先于 member.type"""
        members = [{"userid": "bot1", "type": 1, "join_time": 1_700_000_000, "name": "机器人"}]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        assert result["bot1"].user_type == 1  # 机器人

    async def test_existing_skipped(self, repo: WecomExternalUserRepository) -> None:
        """已存在的 userid 跳过不覆盖"""
        existing = WecomExternalUser(
            wx_user_id="staff_a",
            user_type=4,
            group_name="旧群",
            name="旧名称",
            group_id=99,
        )
        repo.db.add(existing)
        await repo.db.flush()

        members = [
            {
                "userid": "staff_a",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        result = await repo.bulk_upsert_from_group("new_room", "新群", members, "bot1")

        assert "staff_a" in result
        rec = result["staff_a"]
        assert rec.user_type == 4  # 不覆盖
        assert rec.group_name == "旧群"  # 不覆盖
        assert rec.name == "旧名称"  # 不覆盖
        assert rec.group_id == 99  # 不覆盖

    async def test_join_time_millisecond_conversion(self, repo: WecomExternalUserRepository) -> None:
        """join_time 秒级转毫秒（×1000）"""
        members = [
            {
                "userid": "new_user",
                "type": 2,
                "join_time": 1_700_000_000,
                "name": "新用户",
            }
        ]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        assert result["new_user"].join_time == 1_700_000_000_000

    async def test_unknown_type_default_to_4(self, repo: WecomExternalUserRepository) -> None:
        """其他/缺失 type 映射为 user_type=4（未知）"""
        members = [
            {
                "userid": "unknown_1",
                "type": 99,
                "join_time": 1_700_000_000,
                "name": "未知1",
            },
            {
                "userid": "unknown_2",
                "join_time": 1_700_000_000,
                "name": "未知2",
            },  # 无 type
        ]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        assert result["unknown_1"].user_type == 4
        assert result["unknown_2"].user_type == 4

    async def test_empty_members(self, repo: WecomExternalUserRepository) -> None:
        """空成员列表返回空字典"""
        result = await repo.bulk_upsert_from_group("room1", "测试群", [], "bot1")
        assert result == {}

    async def test_existing_but_deleted_skipped(self, repo: WecomExternalUserRepository) -> None:
        """is_deleted=1 的记录被跳过，不会重复 INSERT 引发 UniqueViolation"""
        existing = WecomExternalUser(
            wx_user_id="deleted_user",
            user_type=2,
            group_name="群1",
            name="已删除",
            is_deleted=1,
        )
        repo.db.add(existing)
        await repo.db.flush()

        members: List[Dict] = [
            {
                "userid": "deleted_user",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        # 不抛 UniqueViolation 即通过
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1")

        # 确认数据库中仍只有一条记录（没有重复 INSERT）
        count_result = await repo.db.execute(
            select(func.count()).select_from(WecomExternalUser).where(WecomExternalUser.wx_user_id == "deleted_user")
        )
        assert count_result.scalar_one() == 1
        # 已删除记录不在活跃结果中
        assert "deleted_user" not in result


@pytest.mark.usefixtures("db_session")
class TestBulkUpsertUpdateExisting:
    """bulk_upsert_from_group(update_existing=True) 更新已有记录"""

    async def test_update_existing_fields(self, repo: WecomExternalUserRepository) -> None:
        """update_existing=True 时已有记录 name/user_type/group_name 被更新"""
        existing = WecomExternalUser(wx_user_id="staff_a", user_type=4, group_name="旧群", name="旧名称")
        repo.db.add(existing)
        await repo.db.flush()
        old_id = existing.id

        members: List[Dict] = [
            {
                "userid": "staff_a",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        result = await repo.bulk_upsert_from_group("new_room", "新群", members, "bot1", update_existing=True)

        assert "staff_a" in result
        rec = result["staff_a"]
        assert rec.name == "新名称"  # 更新
        assert rec.user_type == 2  # member.type=1 → 员工(2)
        assert rec.group_name == "新群"  # 更新
        assert rec.id == old_id  # 同一条记录

    async def test_group_id_not_updated(self, repo: WecomExternalUserRepository) -> None:
        """update_existing=True 时 group_id 不被更新"""
        existing = WecomExternalUser(
            wx_user_id="staff_b",
            user_type=4,
            group_name="旧群",
            name="旧名称",
            group_id=99,
        )
        repo.db.add(existing)
        await repo.db.flush()

        members = [
            {
                "userid": "staff_b",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        result = await repo.bulk_upsert_from_group("new_room", "新群", members, "bot1", update_existing=True)

        assert result["staff_b"].group_id == 99  # 不更新

    async def test_update_existing_false_behavior_unchanged(self, repo: WecomExternalUserRepository) -> None:
        """update_existing=False（默认）时行为不变，已有记录跳过不更新"""
        existing = WecomExternalUser(wx_user_id="staff_c", user_type=4, group_name="旧群", name="旧名称")
        repo.db.add(existing)
        await repo.db.flush()

        members = [
            {
                "userid": "staff_c",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        result = await repo.bulk_upsert_from_group("new_room", "新群", members, "bot1")

        assert result["staff_c"].name == "旧名称"  # 不更新
        assert result["staff_c"].user_type == 4  # 不更新

    async def test_update_existing_new_member_inserted(self, repo: WecomExternalUserRepository) -> None:
        """update_existing=True 时新成员正常 INSERT"""
        members = [
            {
                "userid": "new_user",
                "type": 2,
                "join_time": 1_700_000_000,
                "name": "新成员",
            }
        ]
        result = await repo.bulk_upsert_from_group("room1", "测试群", members, "bot1", update_existing=True)

        assert "new_user" in result
        assert result["new_user"].user_type == 3  # 客户

    async def test_update_existing_deleted_record_updated(self, repo: WecomExternalUserRepository) -> None:
        """update_existing=True 时已逻辑删除的记录也被更新并出现在 result_map"""
        existing = WecomExternalUser(
            wx_user_id="del_user",
            user_type=4,
            group_name="旧群",
            name="旧名称",
            is_deleted=1,
        )
        repo.db.add(existing)
        await repo.db.flush()

        members = [
            {
                "userid": "del_user",
                "type": 1,
                "join_time": 1_700_000_000,
                "name": "新名称",
            }
        ]
        result = await repo.bulk_upsert_from_group("room1", "新群", members, "bot1", update_existing=True)

        assert "del_user" in result
        assert result["del_user"].name == "新名称"
        assert result["del_user"].user_type == 2


@pytest.mark.usefixtures("db_session")
class TestEnsurePlaceholder:
    """ensure_placeholder 兜底占位"""

    async def test_insert_placeholder(self, repo: WecomExternalUserRepository) -> None:
        """不存在的 userid 插入 type=4、name=userid 的占位记录"""
        record = await repo.ensure_placeholder("ghost_user")
        assert record.wx_user_id == "ghost_user"
        assert record.user_type == 4
        assert record.name == "ghost_user"
        assert record.group_id == 0
        assert record.id is not None

    async def test_existing_returned(self, repo: WecomExternalUserRepository) -> None:
        """已存在的 userid（含已删除）直接返回"""
        existing = WecomExternalUser(
            wx_user_id="existing_user",
            user_type=2,
            group_name="群1",
            name="已有",
            is_deleted=1,
        )
        repo.db.add(existing)
        await repo.db.flush()

        record = await repo.ensure_placeholder("existing_user")
        assert record.name == "已有"
        assert record.user_type == 2


@pytest.mark.usefixtures("db_session")
class TestListPaginated:
    """list_paginated 分页查询"""

    async def _setup_data(self, repo: WecomExternalUserRepository) -> None:
        for i in range(10):
            user_type = 2 if i < 5 else 3
            rec = WecomExternalUser(
                wx_user_id=f"user_{i}",
                user_type=user_type,
                group_name="测试群",
                name=f"用户{i:02d}",
                group_id=i % 3,
            )
            repo.db.add(rec)
        await repo.db.flush()

    async def test_filter_by_user_type(self, repo: WecomExternalUserRepository) -> None:
        """按 user_type 精确过滤"""
        await self._setup_data(repo)
        items, total = await repo.list_paginated(page=1, page_size=20, user_type=2)
        assert total == 5
        assert all(item.user_type == 2 for item in items)

    async def test_filter_by_name(self, repo: WecomExternalUserRepository) -> None:
        """按 name 模糊搜索"""
        await self._setup_data(repo)
        # 验证所有数据创建正确
        all_items, total_all = await repo.list_paginated(page=1, page_size=100)
        assert total_all == 10, f"总数据量应为 10, 实际={total_all}"
        # 验证带 name 过滤的查询
        items, total = await repo.list_paginated(page=1, page_size=20, name="用户0")
        if len(items) > 0:
            # ILIKE 生效时验证第一行
            assert "用户0" in items[0].name
            assert "用户00" in [i.name for i in items]
        else:
            # ILIKE 可能因数据库 locale 不生效，但数据必须存在
            pytest.fail(f"name='用户0' 应匹配至少一条记录, 全量数据={[i.name for i in all_items]}")

    async def test_filter_by_group_id(self, repo: WecomExternalUserRepository) -> None:
        """按 group_id 精确过滤"""
        await self._setup_data(repo)
        items, total = await repo.list_paginated(page=1, page_size=20, group_id=0)
        assert total > 0

    async def test_pagination(self, repo: WecomExternalUserRepository) -> None:
        """分页返回正确"""
        await self._setup_data(repo)
        page1, total = await repo.list_paginated(page=1, page_size=3)
        page2, _ = await repo.list_paginated(page=2, page_size=3)
        assert total == 10
        assert len(page1) == 3
        assert len(page2) == 3
        assert page1[0].id > page2[0].id  # desc 排序
