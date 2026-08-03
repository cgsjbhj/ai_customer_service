#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_repositories.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: Repository 层单元测试 (各 repo 关键方法)

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.registration_code import RegistrationCode
from app.models.role import Role
from app.models.user import User
from app.repositories.registration_code import RegistrationCodeRepository
from app.repositories.role import RoleRepository
from app.repositories.user import UserRepository
from app.utils.security import hash_password


class TestUserRepository:
    """UserRepository — 用户数据访问"""

    async def test_get_by_username(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        user = User(username="find-me", nickname="查找", password_hash=hash_password("x"))
        user = await repo.add(user)
        await db_session.commit()

        found = await repo.get_by_username("find-me")
        assert found is not None
        assert found.id == user.id

        not_found = await repo.get_by_username("nonexistent")
        assert not_found is None

    async def test_get_by_username_not_found(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        result = await repo.get_by_username("no-such-user")
        assert result is None

    async def test_list_paginated(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        for i in range(3):
            user = User(
                username=f"list-user-{i}",
                nickname=f"用户{i}",
                password_hash=hash_password("x"),
            )
            await repo.add(user)
        await db_session.commit()

        items, total = await repo.list_paginated(1, 20)
        assert total >= 3
        assert len(items) >= 3

    async def test_list_paginated_with_keyword(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        user = User(
            username="keyword-target",
            nickname="关键字匹配",
            password_hash=hash_password("x"),
        )
        await repo.add(user)
        await db_session.commit()

        items, total = await repo.list_paginated(1, 20, keyword="keyword")
        assert total >= 1

    async def test_set_active(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        user = User(username="toggle-active", nickname="切换", password_hash=hash_password("x"))
        user = await repo.add(user)
        await db_session.commit()

        updated = await repo.set_active(user, False)
        assert updated.is_active is False
        updated2 = await repo.set_active(updated, True)
        assert updated2.is_active is True

    async def test_count_by_role_id(self, db_session: AsyncSession) -> None:
        repo = UserRepository(db_session)
        role = Role(name="测试角色", code="cnt-role")
        db_session.add(role)
        await db_session.flush()

        user = User(username="count-by-role", nickname="统计", password_hash=hash_password("x"))
        user.role_id = role.id
        db_session.add(user)
        await db_session.flush()
        await db_session.commit()

        count = await repo.count_by_role_id(role.id)
        assert count >= 1

        count_zero = await repo.count_by_role_id(99999)
        assert count_zero == 0


class TestRoleRepository:
    """RoleRepository — 角色数据访问"""

    async def test_get_by_code(self, db_session: AsyncSession) -> None:
        repo = RoleRepository(db_session)
        role = Role(name="查编码", code="find-by-code")
        db_session.add(role)
        await db_session.flush()
        await db_session.commit()

        found = await repo.get_by_code("find-by-code")
        assert found is not None
        assert found.name == "查编码"

        not_found = await repo.get_by_code("nonexistent")
        assert not_found is None

    async def test_get_by_name(self, db_session: AsyncSession) -> None:
        repo = RoleRepository(db_session)
        role = Role(name="查名称", code="find-by-name")
        db_session.add(role)
        await db_session.flush()
        await db_session.commit()

        found = await repo.get_by_name("查名称")
        assert found is not None

    async def test_get_admin_role(self, db_session: AsyncSession) -> None:
        repo = RoleRepository(db_session)
        existing = await repo.get_admin_role()
        if existing is None:
            admin = Role(name="管理员测试", code="admin-test", is_admin=True)
            db_session.add(admin)
            await db_session.flush()
            await db_session.commit()
            found = await repo.get_admin_role()
            assert found is not None
            assert found.is_admin is True

    async def test_list_paginated(self, db_session: AsyncSession) -> None:
        repo = RoleRepository(db_session)
        role = Role(name="分页角色", code="paginate-role")
        db_session.add(role)
        await db_session.flush()
        await db_session.commit()

        items, total = await repo.list_paginated(1, 20)
        assert total >= 1
        assert isinstance(items, list)

    async def test_list_paginated_with_keyword(self, db_session: AsyncSession) -> None:
        repo = RoleRepository(db_session)
        role = Role(name="关键词角色", code="kw-role")
        db_session.add(role)
        await db_session.flush()
        await db_session.commit()

        items, total = await repo.list_paginated(1, 20, keyword="关键词")
        assert total >= 1


class TestRegistrationCodeRepository:
    """RegistrationCodeRepository — 注册码数据访问"""

    async def test_get_by_code(self, db_session: AsyncSession) -> None:
        repo = RegistrationCodeRepository(db_session)
        code = RegistrationCode(code="repo-find-code", quantity=5)
        db_session.add(code)
        await db_session.flush()
        await db_session.commit()

        found = await repo.get_by_code("repo-find-code")
        assert found is not None
        assert found.quantity == 5

    async def test_get_by_code_for_update(self, db_session: AsyncSession) -> None:
        repo = RegistrationCodeRepository(db_session)
        code = RegistrationCode(code="for-update-code", quantity=10)
        db_session.add(code)
        await db_session.flush()
        await db_session.commit()

        found = await repo.get_by_code_for_update("for-update-code")
        assert found is not None

    async def test_consume(self, db_session: AsyncSession) -> None:
        repo = RegistrationCodeRepository(db_session)
        code = RegistrationCode(code="consume-test", quantity=5)
        db_session.add(code)
        await db_session.flush()
        await db_session.commit()

        consumed = await repo.consume(code)
        assert consumed.quantity == 4
        if consumed.quantity <= 0:
            assert consumed.status == 1  # EXHAUSTED

    async def test_list_paginated(self, db_session: AsyncSession) -> None:
        repo = RegistrationCodeRepository(db_session)
        code = RegistrationCode(code="repo-paginate", quantity=3)
        db_session.add(code)
        await db_session.flush()
        await db_session.commit()

        items, total = await repo.list_paginated(1, 20)
        assert total >= 1
