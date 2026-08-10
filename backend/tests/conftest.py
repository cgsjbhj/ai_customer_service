#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: conftest.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: pytest 全局夹具 (TestClient、事务级回滚的测试 DB session 与覆盖 get_db 的端点客户端)

from typing import Any, AsyncGenerator, Dict, Iterator, Set
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import NullPool, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import get_redis_client_dep
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base

# 测试用独立 engine; 实际应通过测试环境变量指向独立测试库 (避免污染开发库)
test_engine = create_async_engine(settings.DATABASE_URL, echo=False, poolclass=NullPool)

# ── 测试用固定用户凭证 ────────────────────────────
_TEST_USERNAME = "testuser"
_TEST_PASSWORD = "Test@123456"
_TEST_REG_CODE = "test-code-for-auth"


@pytest.fixture
def client() -> Iterator[TestClient]:
    """
    提供 FastAPI 测试客户端 (自动走 lifespan 启动/关闭, 不涉及 DB 覆盖)
    :return: TestClient 迭代器
    :rtype: Iterator[TestClient]
    """
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    提供事务级回滚的测试 DB session (每个测试结束回滚, 数据不持久化)
    join_transaction_mode="create_savepoint" 使 service 内的 commit 只释放 savepoint,
    外层事务由本 fixture 统一回滚, 实现测试隔离
    :return: 异步 session 生成器
    :rtype: AsyncGenerator[AsyncSession, None]
    """
    async with test_engine.connect() as connection:
        schema_name = f"test_{uuid4().hex}"
        await connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        await connection.commit()
        try:
            connection = await connection.execution_options(schema_translate_map={None: schema_name})
            transaction = await connection.begin()
            await connection.run_sync(Base.metadata.create_all)
            session = AsyncSession(
                bind=connection,
                expire_on_commit=False,
                autoflush=False,
                join_transaction_mode="create_savepoint",
            )
            try:
                yield session
            finally:
                await session.close()
                await transaction.rollback()
        finally:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
            await connection.commit()


class _FakeRedisStore:
    """内存版 Redis 存储 (进程内 dict), 供集成测试隔离会话数据, 避免真实 Redis 跨事件循环污染"""

    def __init__(self) -> None:
        self.data: Dict[str, Any] = {}

    def get(self, key: str) -> Any:
        return self.data.get(key)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def delete(self, *keys: str) -> None:
        for k in keys:
            self.data.pop(k, None)

    def sadd(self, key: str, *values: str) -> None:
        self.data.setdefault(key, set()).update(values)

    def smembers(self, key: str) -> Set[str]:
        return set(self.data.get(key, set()))


class _FakePipe:
    """verify_and_rotate 用 pipeline 的内存版 (集成测试不测并发, 直接读写 store)"""

    def __init__(self, store: _FakeRedisStore) -> None:
        self._store = store

    async def watch(self, key: str) -> bool:
        return True

    async def get(self, key: str) -> Any:
        return self._store.get(key)

    def multi(self) -> None:
        return None

    def set(self, key: str, value: Any, ex: int = None, **kwargs: Any) -> None:
        self._store.set(key, value)

    async def execute(self) -> bool:
        return True

    async def reset(self) -> None:
        return None


class _FakeRedisConn:
    """TokenService 依赖的 Redis 连接 (get/set/exists/delete/sadd/smembers/pipeline)"""

    def __init__(self, store: _FakeRedisStore) -> None:
        self._store = store

    async def set(self, key: str, value: Any, ex: int = None, **kwargs: Any) -> bool:
        self._store.set(key, value)
        return True

    async def get(self, key: str) -> Any:
        return self._store.get(key)

    async def exists(self, key: str) -> int:
        return 1 if self._store.get(key) is not None else 0

    async def delete(self, *keys: str) -> int:
        count = len([k for k in keys if self._store.get(k) is not None])
        self._store.delete(*keys)
        return count

    async def sadd(self, key: str, *values: str) -> int:
        self._store.sadd(key, *values)
        return len(values)

    async def smembers(self, key: str) -> Set[str]:
        return self._store.smembers(key)

    def pipeline(self, transaction: bool = True) -> _FakePipe:
        return _FakePipe(self._store)


class _FakeRedisClient:
    """内存版 RedisClient, 仅暴露 TokenService 所需接口"""

    def __init__(self) -> None:
        self._store = _FakeRedisStore()

    async def get_conn(self) -> _FakeRedisConn:
        return _FakeRedisConn(self._store)


@pytest.fixture
async def db_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """
    提供覆盖 get_db + 内存版 Redis 的异步端点测试客户端
    (经 ASGITransport 直连 app, 使用 db_session; 会话校验走 _FakeRedisClient, 隔离真实 Redis)
    :param db_session: 事务级回滚的测试 session
    :return: 异步 httpx 客户端生成器
    :rtype: AsyncGenerator[AsyncClient, None]
    """
    fake_redis = _FakeRedisClient()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    def override_get_redis() -> _FakeRedisClient:
        return fake_redis

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis_client_dep] = override_get_redis
    transport = ASGITransport(app=app)
    with patch("app.services.auth_service.get_redis_client", return_value=fake_redis):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def auth_client(db_client: AsyncClient, db_session: AsyncSession) -> AsyncClient:
    """
    提供已登录的测试客户端 (普通用户, 含 Bearer token + db_session 覆盖)
    流程: 先创建注册码 → POST /register → POST /login → 注入 Authorization header
    :param db_client: 异步端点测试客户端
    :param db_session: 测试 DB session
    :return: 已注入 Authorization header 的 AsyncClient
    :rtype: AsyncClient
    """
    from app.models.registration_code import RegistrationCode

    code = RegistrationCode(code=_TEST_REG_CODE, quantity=10)
    db_session.add(code)
    await db_session.flush()

    reg_resp = await db_client.post(
        "/register",
        json={
            "username": _TEST_USERNAME,
            "nickname": "测试用户",
            "password": _TEST_PASSWORD,
            "registration_code": _TEST_REG_CODE,
        },
    )
    assert reg_resp.status_code == 200, f"注册失败: {reg_resp.text}"

    login_resp = await db_client.post(
        "/login",
        json={
            "username": _TEST_USERNAME,
            "password": _TEST_PASSWORD,
        },
    )
    assert login_resp.status_code == 200, f"登录失败: {login_resp.text}"
    token = login_resp.json()["data"]["access_token"]

    db_client.headers["Authorization"] = f"Bearer {token}"
    return db_client


@pytest.fixture
async def admin_auth_client(db_client: AsyncClient, db_session: AsyncSession) -> AsyncClient:
    """
    提供已登录的管理员测试客户端 (管理员角色 + Bearer token)
    流程: 先创建管理员角色 → 创建注册码 → 注册用户 → 分配管理员角色 → 登录
    :param db_client: 异步端点测试客户端
    :param db_session: 测试 DB session
    :return: 已注入 Authorization header 的 AsyncClient
    :rtype: AsyncClient
    """
    from uuid import uuid4

    from app.models.registration_code import RegistrationCode
    from app.models.role import Role
    from app.repositories.role import RoleRepository
    from app.repositories.user import UserRepository

    # 复用已有 admin 角色（dev 库中 seed 脚本可能已创建）
    role_repo = RoleRepository(db_session)
    admin_role = await role_repo.get_by_code("admin")
    if admin_role is None:
        admin_role = Role(name="管理员", code="admin", is_admin=True)
        db_session.add(admin_role)
        await db_session.flush()

    admin_reg_code = f"test-admin-code-{uuid4().hex[:8]}"
    code = RegistrationCode(code=admin_reg_code, quantity=10)
    db_session.add(code)
    await db_session.flush()

    admin_username = f"adminuser-{uuid4().hex[:6]}"

    reg_resp = await db_client.post(
        "/register",
        json={
            "username": admin_username,
            "nickname": "管理员",
            "password": _TEST_PASSWORD,
            "registration_code": admin_reg_code,
        },
    )
    assert reg_resp.status_code == 200, f"管理员注册失败: {reg_resp.text}"

    repo = UserRepository(db_session)
    admin_user = await repo.get_by_username(admin_username)
    assert admin_user is not None
    admin_user.role_id = admin_role.id
    await db_session.flush()

    login_resp = await db_client.post(
        "/login",
        json={
            "username": admin_username,
            "password": _TEST_PASSWORD,
        },
    )
    assert login_resp.status_code == 200, f"管理员登录失败: {login_resp.text}"
    token = login_resp.json()["data"]["access_token"]

    db_client.headers["Authorization"] = f"Bearer {token}"
    return db_client
