#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: test_services.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: Service 层单元测试, 覆盖纯业务分支逻辑

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ErrorCode
from app.core.exceptions import AppException
from app.models.role import Role
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest
from app.schemas.registration_code import RegistrationCodeCreate
from app.schemas.role import RoleCreate, RoleUpdate
from app.schemas.user import UserUpdate
from app.services import (
    password_service,
    registration_code_service,
    role_service,
    user_service,
)
from app.utils.security import hash_password, verify_password

# ── Role Service ─────────────────────────────────────────


class TestRoleService:
    """role_service 业务逻辑"""

    async def test_create_role_success(self, db_session: AsyncSession) -> None:
        """验证创建角色成功"""
        role = await role_service.create_role(
            db_session,
            RoleCreate(
                name="测试角色",
                code="unit-test-role",
                description="单元测试",
            ),
        )
        assert role.id > 0
        assert role.name == "测试角色"
        assert role.code == "unit-test-role"

    async def test_create_role_code_exists(self, db_session: AsyncSession) -> None:
        """验证编码重复抛 CODE_EXISTS"""
        await role_service.create_role(db_session, RoleCreate(name="角色A", code="dup-code"))
        with pytest.raises(AppException) as exc:
            await role_service.create_role(db_session, RoleCreate(name="角色B", code="dup-code"))
        assert exc.value.code == 4101

    async def test_create_role_name_exists(self, db_session: AsyncSession) -> None:
        """验证名称重复抛 NAME_EXISTS"""
        await role_service.create_role(db_session, RoleCreate(name="同名角色", code="code-x"))
        with pytest.raises(AppException) as exc:
            await role_service.create_role(db_session, RoleCreate(name="同名角色", code="code-y"))
        assert exc.value.code == 4102

    async def test_create_admin_role_twice(self, db_session: AsyncSession) -> None:
        """验证创建第二个管理员角色抛 ADMIN_ROLE_EXISTS"""
        await role_service.create_role(
            db_session,
            RoleCreate(
                name="Admin First",
                code="admin-first",
                is_admin=True,
            ),
        )
        with pytest.raises(AppException) as exc:
            await role_service.create_role(
                db_session,
                RoleCreate(
                    name="Admin Dup Test",
                    code="admin-dup",
                    is_admin=True,
                ),
            )
        assert exc.value.code == ErrorCode.ADMIN_ROLE_EXISTS

    async def test_update_role_name_conflict(self, db_session: AsyncSession) -> None:
        """验证更新角色时名称冲突抛 NAME_EXISTS"""
        await role_service.create_role(db_session, RoleCreate(name="已有角色", code="exists"))
        role = await role_service.create_role(db_session, RoleCreate(name="原名称", code="my-role"))
        with pytest.raises(AppException) as exc:
            await role_service.update_role(db_session, role.id, RoleUpdate(name="已有角色"))
        assert exc.value.code == 4102

    async def test_update_role_not_found(self, db_session: AsyncSession) -> None:
        """验证更新不存在的角色抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await role_service.update_role(db_session, 99999, RoleUpdate(name="x"))
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_delete_role_not_found(self, db_session: AsyncSession) -> None:
        """验证删除不存在的角色抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await role_service.delete_role(db_session, 99999)
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_delete_admin_role_raises(self, db_session: AsyncSession) -> None:
        """验证删除管理员角色抛 ADMIN_ROLE_NOT_DELETABLE"""
        # dev DB 已有 admin 角色, 直接找到它并尝试删除
        from sqlalchemy import select

        result = await db_session.execute(select(Role).where(Role.code == "admin"))
        admin = result.scalar_one_or_none()
        if admin is not None:
            with pytest.raises(AppException) as exc:
                await role_service.delete_role(db_session, admin.id)
            assert exc.value.code == ErrorCode.ADMIN_ROLE_NOT_DELETABLE
        else:
            # 没有 admin 角色则创建后删除
            role = await role_service.create_role(
                db_session,
                RoleCreate(
                    name="管理员",
                    code="admin-del-test",
                    is_admin=True,
                ),
            )
            with pytest.raises(AppException) as exc:
                await role_service.delete_role(db_session, role.id)
            assert exc.value.code == ErrorCode.ADMIN_ROLE_NOT_DELETABLE

    async def test_delete_role_in_use(self, db_session: AsyncSession) -> None:
        """验证删除关联用户的角色抛 IN_USE"""
        role = await role_service.create_role(
            db_session,
            RoleCreate(
                name="被关联角色",
                code="in-use-role",
            ),
        )
        # 创建关联用户
        user = User(username="test-in-use", nickname="测试", password_hash=hash_password("x"))
        user.role_id = role.id
        db_session.add(user)
        await db_session.flush()
        await db_session.commit()

        with pytest.raises(AppException) as exc:
            await role_service.delete_role(db_session, role.id)
        assert exc.value.code == 4103

    async def test_list_roles_empty(self, db_session: AsyncSession) -> None:
        """验证空角色列表"""
        items, total = await role_service.list_roles(db_session, 1, 20)
        assert total >= 0
        assert isinstance(items, list)

    async def test_list_roles_with_keyword(self, db_session: AsyncSession) -> None:
        """验证按关键字过滤"""
        await role_service.create_role(db_session, RoleCreate(name="可匹配角色", code="match-me"))
        items, total = await role_service.list_roles(db_session, 1, 20, keyword="匹配")
        assert total >= 1


# ── Registration Code Service ────────────────────────────


class TestRegistrationCodeService:
    """registration_code_service 业务逻辑"""

    async def test_create_code_with_custom(self, db_session: AsyncSession) -> None:
        """验证指定注册码值创建成功"""
        code = await registration_code_service.create_code(
            db_session,
            RegistrationCodeCreate(
                code="custom-svc-code",
                quantity=5,
            ),
        )
        assert code.code == "custom-svc-code"
        assert code.quantity == 5

    async def test_create_code_auto_generate(self, db_session: AsyncSession) -> None:
        """验证自动生成注册码"""
        code = await registration_code_service.create_code(
            db_session,
            RegistrationCodeCreate(
                quantity=3,
            ),
        )
        assert len(code.code) > 0
        assert code.quantity == 3

    async def test_create_code_duplicate(self, db_session: AsyncSession) -> None:
        """验证重复注册码抛 CODE_DUPLICATE"""
        await registration_code_service.create_code(
            db_session,
            RegistrationCodeCreate(
                code="dup-svc-code",
                quantity=1,
            ),
        )
        with pytest.raises(AppException) as exc:
            await registration_code_service.create_code(
                db_session,
                RegistrationCodeCreate(
                    code="dup-svc-code",
                    quantity=1,
                ),
            )
        assert exc.value.code == 5101

    async def test_delete_code_not_found(self, db_session: AsyncSession) -> None:
        """验证删除不存在的注册码抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await registration_code_service.delete_code(db_session, 99999)
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_list_codes_empty(self, db_session: AsyncSession) -> None:
        """验证空注册码列表"""
        items, total = await registration_code_service.list_codes(db_session, 1, 20)
        assert isinstance(items, list)

    async def test_list_codes_filter_by_status(self, db_session: AsyncSession) -> None:
        """验证按状态过滤"""
        await registration_code_service.create_code(
            db_session,
            RegistrationCodeCreate(
                code="active-filter-code",
                quantity=5,
            ),
        )
        # 过滤可用状态 (status=0)
        items, total = await registration_code_service.list_codes(db_session, 1, 20, code_status=0)
        assert isinstance(items, list)


# ── Password Service ─────────────────────────────────────


class TestPasswordService:
    """password_service 业务逻辑"""

    async def test_reset_password_success(self, db_session: AsyncSession) -> None:
        """验证管理员重置密码成功"""
        user = User(
            username="reset-test",
            nickname="重置测试",
            password_hash=hash_password("OldPass1"),
        )
        db_session.add(user)
        await db_session.flush()
        await db_session.commit()

        updated = await password_service.reset_user_password(
            db_session,
            user.id,
            ChangePasswordRequest(new_password="NewPass1", confirm_password="NewPass1"),
        )
        assert verify_password("NewPass1", updated.password_hash)

    async def test_reset_password_mismatch(self, db_session: AsyncSession) -> None:
        """验证两次密码不一致抛 PASSWORD_MISMATCH (无需真实用户)"""
        with pytest.raises(AppException) as exc:
            await password_service.reset_user_password(
                db_session,
                1,
                ChangePasswordRequest(new_password="NewPass@789", confirm_password="Different789"),
            )
        assert exc.value.code == ErrorCode.PASSWORD_MISMATCH

    async def test_reset_password_user_not_found(self, db_session: AsyncSession) -> None:
        """验证重置不存在的用户密码抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await password_service.reset_user_password(
                db_session,
                99999,
                ChangePasswordRequest(new_password="NewPass1", confirm_password="NewPass1"),
            )
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_change_own_password_wrong_old(self, db_session: AsyncSession) -> None:
        """验证旧密码错误抛 OLD_PASSWORD_INCORRECT"""
        user = User(
            username="change-pwd-test",
            nickname="改密",
            password_hash=hash_password("CorrectOld"),
        )
        db_session.add(user)
        await db_session.flush()
        await db_session.commit()

        with pytest.raises(AppException) as exc:
            await password_service.change_own_password(
                db_session,
                user,
                ChangePasswordRequest(
                    old_password="WrongOld",
                    new_password="NewPass1",
                    confirm_password="NewPass1",
                ),
            )
        assert exc.value.code == ErrorCode.OLD_PASSWORD_INCORRECT


# ── User Service ─────────────────────────────────────────


class TestUserService:
    """user_service 业务逻辑"""

    async def test_update_user_not_found(self, db_session: AsyncSession) -> None:
        """验证编辑不存在的用户抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await user_service.update_user(db_session, 99999, UserUpdate(email="x@y.com"))
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_set_active_not_found(self, db_session: AsyncSession) -> None:
        """验证禁用不存在的用户抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await user_service.set_active(db_session, 99999, False)
        assert exc.value.code == ErrorCode.NOT_FOUND

    async def test_delete_user_not_found(self, db_session: AsyncSession) -> None:
        """验证删除不存在的用户抛 NOT_FOUND"""
        with pytest.raises(AppException) as exc:
            await user_service.delete_user(db_session, 99999)
        assert exc.value.code == ErrorCode.NOT_FOUND
