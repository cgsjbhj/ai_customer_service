#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: seed_e2e_wecom_user.py
# @Author: 金松
# @Date: 2026/7/15
# @Desc: E2E 测试预置数据 — 插入 3 条 wecom_external_users 记录

"""
Usage:
    cd /Users/jiso/Documents/guanmai_code/GMCustomerService/backend
    APP_ENV=development .venv/bin/python3 scripts/seed_e2e_wecom_user.py

输出插入记录的 ID，供测试使用。脚本可重复执行（幂等：先删除同名 wx_user_id 的记录）。
"""

import asyncio
import os
import sys

# 确保 APP_ENV 已设置
if "APP_ENV" not in os.environ:
    os.environ["APP_ENV"] = "development"

# 将 backend 根目录加入 sys.path，使 from app 导入生效
_backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_root not in sys.path:
    sys.path.insert(0, _backend_root)

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.wecom_user import WecomExternalUser  # noqa: E402


async def seed() -> None:
    async with AsyncSessionLocal() as session:
        # ── 先清理可能残留的 test_e2e_ 记录 ──────────────────
        from sqlalchemy import delete

        stmt = delete(WecomExternalUser).where(WecomExternalUser.wx_user_id.like("test_e2e_%"))
        await session.execute(stmt)
        await session.commit()

        # ── 插入 3 条测试记录 ──────────────────────────────
        users = [
            WecomExternalUser(
                wx_user_id="test_e2e_zhangsan",
                user_type=2,  # 员工
                name="张三",
                group_name="测试群A",
                group_id=10,
                join_time=1_700_000_000_000,
            ),
            WecomExternalUser(
                wx_user_id="test_e2e_lisi",
                user_type=3,  # 客户
                name="李四",
                group_name="测试群A",
                group_id=10,
                join_time=1_700_000_000_001,
            ),
            WecomExternalUser(
                wx_user_id="test_e2e_wangwu",
                user_type=1,  # 机器人
                name="王五",
                group_name="测试群B",
                group_id=20,
                join_time=1_700_000_000_002,
            ),
        ]
        session.add_all(users)
        await session.flush()

        # 打印插入记录的 ID
        print("预置数据已插入，ID 清单：")
        for u in users:
            print(f"  id={u.id}, wx_user_id={u.wx_user_id}, name={u.name}, user_type={u.user_type}")

        await session.commit()
        print("\n预置数据提交成功。")


def clean() -> None:
    """清理所有 test_e2e_ 前缀的记录（同步包装）"""
    asyncio.run(_clean())


async def _clean() -> None:
    async with AsyncSessionLocal() as session:
        from sqlalchemy import select

        result = await session.execute(select(WecomExternalUser).where(WecomExternalUser.wx_user_id.like("test_e2e_%")))
        rows = result.scalars().all()
        for row in rows:
            await session.delete(row)
        await session.commit()
        print(f"已清理 {len(rows)} 条 test_e2e_ 记录。")
        for row in rows:
            print(f"  已删除: id={row.id}, wx_user_id={row.wx_user_id}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "clean":
        clean()
    else:
        asyncio.run(seed())
