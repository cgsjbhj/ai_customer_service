#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_coverage_targets.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 精准覆盖剩余低覆盖率模块的单元测试

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.role import Role
from app.models.user import User
from app.repositories.base import BaseRepository
from app.repositories.user import UserRepository
from app.schemas.auth import ChangePasswordRequest
from app.schemas.user import UserUpdate
from app.services import password_service, user_service
from app.utils.security import hash_password, verify_password


class TestUserServiceSuccess:
    """user_service 成功路径"""

    async def test_update_user_success(self, db_session: AsyncSession) -> None:
        """验证更新用户邮箱成功"""
        repo = UserRepository(db_session)
        user = User(username="upd-svc", nickname="更新", password_hash=hash_password("x"))
        user = await repo.add(user)
        await db_session.commit()
        await db_session.refresh(user)

        updated = await user_service.update_user(
            db_session,
            user.id,
            UserUpdate(email="new@test.com"),
        )
        assert updated.email == "new@test.com"

    async def test_set_active_success(self, db_session: AsyncSession) -> None:
        """验证禁用用户成功"""
        repo = UserRepository(db_session)
        user = User(username="act-svc", nickname="启用", password_hash=hash_password("x"))
        user = await repo.add(user)
        await db_session.commit()

        updated = await user_service.set_active(db_session, user.id, False)
        assert updated.is_active is False

    async def test_delete_user_success(self, db_session: AsyncSession) -> None:
        """验证删除用户成功"""
        repo = UserRepository(db_session)
        user = User(username="del-svc", nickname="删除", password_hash=hash_password("x"))
        user = await repo.add(user)
        await db_session.commit()

        deleted = await user_service.delete_user(db_session, user.id)
        assert deleted.id == user.id


class TestPasswordServiceChangePassword:
    """password_service.change_own_password — 改密成功路径"""

    async def test_change_own_password_success(self, db_session: AsyncSession) -> None:
        """验证改密成功"""
        user = User(
            username="chg-pwd-svc",
            nickname="改密",
            password_hash=hash_password("OldPass1"),
        )
        db_session.add(user)
        await db_session.flush()
        await db_session.commit()

        updated = await password_service.change_own_password(
            db_session,
            user,
            ChangePasswordRequest(
                old_password="OldPass1",
                new_password="NewPass123",
                confirm_password="NewPass123",
            ),
        )
        assert verify_password("NewPass123", updated.password_hash)


class TestBaseRepositoryDeleteById:
    """BaseRepository.delete_by_id — 按主键逻辑删除"""

    async def test_delete_by_id(self, db_session: AsyncSession) -> None:
        """验证按主键逻辑删除"""
        repo = BaseRepository(Role, db_session)
        role = Role(name="待删除", code="to-delete-repo")
        db_session.add(role)
        await db_session.flush()
        await db_session.commit()

        await repo.delete_by_id(role.id)
        await db_session.commit()

        found = await repo.get_by_id(role.id)
        assert found is None


class TestDatabaseCore:
    """core/database.py — 数据库核心"""

    async def test_get_db_yields_session(self, db_session: AsyncSession) -> None:
        """验证 get_db 生成器产出 AsyncSession"""
        async for session in get_db():
            assert session is not None
            break
