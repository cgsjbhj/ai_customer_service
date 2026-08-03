#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: seed.py
# @Author: 金松
# @Date: 2026/7/7
# @Desc: 初始化种子数据：管理员角色 + admin 用户
# 用法: cd backend && .venv/bin/python3 -m scripts.seed

import asyncio

from app.core.database import AsyncSessionLocal
from app.models.role import Role
from app.repositories.role import RoleRepository
from app.repositories.user import UserRepository
from app.utils.security import hash_password


async def seed() -> None:
    """创建初始管理员角色和 admin 用户"""
    async with AsyncSessionLocal() as db:
        role_repo = RoleRepository(db)
        user_repo = UserRepository(db)

        # ── 1. 创建管理员角色 ──────────────────────────────────
        role = await role_repo.get_by_code("admin")
        if role is None:
            role = Role(
                name="管理员",
                code="admin",
                description="系统管理员，拥有全部权限",
                is_admin=True,
            )
            role = await role_repo.add(role)
            print(f"✅ 管理员角色已创建: id={role.id}")
        else:
            print(f"⏭️  管理员角色已存在: id={role.id}")

        # ── 2. 创建 admin 用户 ─────────────────────────────────
        user = await user_repo.get_by_username("admin")
        if user is None:
            user_data = {
                "username": "admin",
                "nickname": "admin",
                "password_hash": hash_password("gm_123456"),
                "is_active": True,
                "role_id": role.id,
            }
            from app.models.user import User

            user = User(**user_data)
            user = await user_repo.add(user)
            print(f"✅ admin 用户已创建: id={user.id}")
        else:
            print(f"⏭️  admin 用户已存在: id={user.id}")

        await db.commit()

    print("🎉 种子数据初始化完成")


if __name__ == "__main__":
    asyncio.run(seed())
