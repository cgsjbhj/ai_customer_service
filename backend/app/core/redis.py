#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: redis.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: Redis 客户端单例 (按 db 分实例, 连接池复用, 自动重连 + Lua 脚本)

import asyncio
import functools
import hashlib
import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import redis.asyncio as aioredis
from redis.asyncio import Redis as AIORedis
from redis.asyncio.connection import ConnectionPool

from app.core.config import settings
from utils.logger_setup import logger

# ============================================================
# DB 分配说明 (写死在代码中, 通过 config.py 的 REDIS_URL 连接)
#   db 0: 业务缓存 (会话消息序号、未读消息、通用缓存等)
#   db 1: FastStream 任务队列 (由 FastStream Broker 自管理, 不走本模块)
#   -- 新增用途时请在此注释 --
# ============================================================

# 解析 REDIS_URL 提取 host / port / password, 移除 db 部分 (由具体实例指定)
def _parse_redis_url(url: str) -> Tuple[str, int, str]:
    """
    解析 redis:// 格式连接 URL, 提取 host / port / password

    :param url: 如 redis://:foobared@127.0.0.1:6379/0
    :return: (host, port, password)
    """
    parsed = urlparse(url)
    host: str = parsed.hostname or "127.0.0.1"
    port: int = parsed.port or 6379
    password: str = parsed.password or ""
    return host, port, password


_REDIS_HOST, _REDIS_PORT, _REDIS_PASSWORD = _parse_redis_url(settings.REDIS_URL)

# ---- Seq ID 相关常量 ----
SEQ_CACHE_PREFIX = "seq:conv:"
SEQ_CACHE_TTL = 1800  # 30 分钟


def _async_reconnect_decorator(func):
    """
    Redis 异步自动重连装饰器
    在遇到 ConnectionError / TimeoutError 时自动重试并重建连接
    """

    @functools.wraps(func)
    async def wrapper(self, *args, **kwargs):
        for i in range(self.retry_times + 1):
            try:
                if not self._conn and not await self._init_pool():
                        logger.warning(f"Redis 连接异常, 正在进行第 {i + 1} 次重试")
                        await asyncio.sleep(self.retry_interval)
                        continue
                await self._conn.ping()
                result = await func(self, *args, **kwargs)
                return result

            except (aioredis.ConnectionError, aioredis.TimeoutError) as e:
                if i == self.retry_times:
                    logger.error(f"Redis 操作失败, 已达最大重试次数: {e}")
                    raise
                logger.warning(f"Redis 连接异常, 正在进行第 {i + 1} 次重试: {e}")
                await asyncio.sleep(self.retry_interval)
                self._conn = None
            except Exception as e:
                logger.error(f"Redis 操作异常: {e}")
                raise

    return wrapper


class RedisClient:
    """
    异步 Redis 客户端单例 (按 db 分实例, 连接池复用)

    单例标识: (host, port, db_number)
    实例化后调用 get_conn() 获取原生 aioredis.Redis 连接 (懒加载).
    提供 get / set / exists  / execute_lua_script 等封装方法 (带自动重连).

    用法:
        raw_conn: AIORedis    = await get_redis(db=0)          # 原生 API
        client:   RedisClient = await get_redis_client(db=0)   # 封装 API
    """

    _instances: Dict[Tuple[str, int, int], "RedisClient"] = {}
    _instance_lock = threading.Lock()
    _lua_scripts: Dict[str, str] = {}

    def __new__(
        cls, host: str, port: int, db: int, password: str, **kwargs
    ) -> "RedisClient":
        key = (host, port, db)
        if key not in cls._instances:
            with cls._instance_lock:
                if key not in cls._instances:
                    logger.info(f"创建 RedisClient 实例: host={host}, port={port}, db={db}")
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instances[key] = instance
        return cls._instances[key]

    def __init__(
        self,
        host: str,
        port: int,
        db: int,
        password: str,
        max_connections: int = 100,
        retry_times: int = 3,
        retry_interval: int = 3,
    ):
        """
        :param host: Redis 主机地址
        :param port: Redis 端口
        :param db: 数据库编号 (0/2/3 等)
        :param password: Redis 密码
        :param max_connections: 连接池最大连接数, 默认 100
        :param retry_times: 连接失败重试次数, 默认 3
        :param retry_interval: 重试间隔 (秒), 默认 3
        """
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self._host = host
        self._port = port
        self._db = db
        self._password = password
        self._max_connections = max_connections
        self.retry_times = retry_times
        self.retry_interval = retry_interval

        self._conn: Optional[AIORedis] = None
        self._pool_lock = asyncio.Lock()

        # Lua 脚本目录: backend/app/core/lua_scripts/
        self._lua_scripts_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "lua_scripts"
        )

    async def _init_pool(self) -> bool:
        """
        初始化连接池 (线程安全, 双重检查)
        包含 ping 验证, 失败时 self._conn 保持 None
        """
        async with self._pool_lock:
            if self._conn is not None:
                try:
                    await self._conn.ping()
                    return True
                except (aioredis.ConnectionError, aioredis.TimeoutError):
                    self._conn = None

            try:
                pool = ConnectionPool(
                    host=self._host,
                    port=self._port,
                    db=self._db,
                    password=self._password,
                    max_connections=self._max_connections,
                    decode_responses=True,
                    socket_keepalive=True,
                )
                self._conn = AIORedis(connection_pool=pool)
                await self._conn.ping()
                logger.info(f"Redis 连接池初始化成功: db={self._db}")
                return True
            except (aioredis.ConnectionError, aioredis.TimeoutError) as e:
                logger.error(f"Redis 连接池初始化失败: db={self._db}, err={e}")
                self._conn = None
                return False

    async def get_conn(self) -> AIORedis:
        """获取底层 aioredis.Redis 连接 (懒加载, 自动初始化)"""
        if self._conn is None:
            await self._init_pool()
        return self._conn

    # ---- 基础操作方法 (带自动重连) ----

    @_async_reconnect_decorator
    async def get(self, key: str) -> Optional[str]:
        """获取键值"""
        return await self._conn.get(key)

    @_async_reconnect_decorator
    async def set(
        self,
        key: str,
        value: Any,
        ex: Optional[int] = None,
        px: Optional[int] = None,
        nx: bool = False,
        xx: bool = False,
    ) -> bool:
        """
        设置键值
        :param ex: 过期时间, 单位秒
        :param px: 过期时间, 单位毫秒
        :param nx: 仅当键不存在时设置
        :param xx: 仅当键存在时设置
        """
        return await self._conn.set(key, value, ex=ex, px=px, nx=nx, xx=xx)

    @_async_reconnect_decorator
    async def exists(self, key: str) -> bool:
        """检查键是否存在"""
        res = await self._conn.exists(key)
        return res == 1

    # ---- 业务方法 ----

    async def get_seq_id(self, session_id: str, db_max_seq: int = 0) -> int:
        """
        原子递增会话消息序号 (Redis INCR)

        流程:
        1. Redis INCR 尝试递增
        2. 如果返回 1 (新 key), 说明缓存未命中, 用 db_max_seq 覆盖并 INCR
        3. 设置 30 分钟 TTL, 每次访问自动刷新

        :param session_id: 会话标识 (UUID)
        :param db_max_seq: 数据库中当前最大 seq_id, 缓存未命中时从此值开始
        :return: 递增后的序号
        """
        key = f"{SEQ_CACHE_PREFIX}{session_id}"
        conn = await self.get_conn()
        seq = await conn.incr(key)
        if seq == 1 and db_max_seq > 0:
            await conn.set(key, str(db_max_seq))
            seq = await conn.incr(key)
        await conn.expire(key, SEQ_CACHE_TTL)
        return seq

    async def clear_seq_cache(self, session_id: str) -> None:
        """
        清除会话序号缓存 (用于测试或数据重置)

        :param session_id: 会话标识
        """
        conn = await self.get_conn()
        await conn.delete(f"{SEQ_CACHE_PREFIX}{session_id}")

    # ---- Lua 脚本管理 ----

    async def init_lua_scripts(self) -> bool:
        """
        初始化 Lua 脚本目录并自动加载所有 .lua 文件
        目录不存在时自动创建
        """
        try:
            if not os.path.exists(self._lua_scripts_path):
                os.makedirs(self._lua_scripts_path)
                logger.info(f"已创建 Lua 脚本目录: {self._lua_scripts_path}")

            lua_files = [
                f
                for f in os.listdir(self._lua_scripts_path)
                if f.endswith(".lua") and os.path.isfile(os.path.join(self._lua_scripts_path, f))
            ]
            if not lua_files:
                logger.info(f"Lua 脚本目录为空: {self._lua_scripts_path}")
                return True

            loaded_count = 0
            for lua_file in lua_files:
                script_path = os.path.join(self._lua_scripts_path, lua_file)
                script_name = os.path.splitext(lua_file)[0]
                try:
                    await self._load_lua_script(script_name, script_path)
                    loaded_count += 1
                    logger.info(f"已加载 Lua 脚本: {lua_file} -> {script_name}")
                except Exception as e:
                    logger.error(f"加载 Lua 脚本失败 {lua_file}: {e}")
                    continue

            logger.info(f"Lua 脚本加载完成: {loaded_count}/{len(lua_files)}")
            return True
        except Exception as e:
            logger.error(f"初始化 Lua 脚本目录失败: {e}")
            return False

    async def _load_lua_script(self, script_name: str, script_path: str) -> None:
        """
        将单个 Lua 脚本加载到 Redis 脚本缓存

        :param script_name: 脚本名称 (不带后缀)
        :param script_path: .lua 文件路径
        """
        with open(script_path, "rb") as f:
            lua_content = f.read()
        content_sha1 = hashlib.sha1(lua_content).hexdigest()

        exists = await self._conn.script_exists(content_sha1)
        if not exists[0]:
            content_sha1 = await self._conn.script_load(lua_content)
        self.__class__._lua_scripts[script_name] = content_sha1

    @_async_reconnect_decorator
    async def execute_lua_script(
        self, script_name: str, _key: str, *args: Any
    ) -> Any:
        """
        执行已注册的 Lua 脚本

        :param script_name: 脚本名称 (不带后缀)
        :param _key: Lua 脚本中 KEYS[1] 的键
        :param args: Lua 脚本 ARGV 参数
        :return: 脚本执行结果
        """
        if script_name not in self._lua_scripts:
            script_path = os.path.join(self._lua_scripts_path, f"{script_name}.lua")
            if os.path.isfile(script_path):
                await self._load_lua_script(script_name, script_path)
            else:
                logger.error(f"Lua 脚本未找到: {script_name}")
                return False

        data_args = self._handle_lua_script_params(args)
        for _ in range(3):
            sha1 = self._lua_scripts[script_name]
            try:
                result = await self._conn.evalsha(sha1, 1, _key, *data_args)
                return self._handle_lua_script_result(result)
            except aioredis.NoScriptError:
                # SHA1 缓存丢失, 重新加载
                script_path = os.path.join(self._lua_scripts_path, f"{script_name}.lua")
                if os.path.isfile(script_path):
                    await self._load_lua_script(script_name, script_path)
                continue
            except aioredis.RedisError as e:
                logger.error(f"Redis 执行 Lua 脚本出错 {script_name}: {e}")
                continue
            except Exception as e:
                logger.error(f"执行 Lua 脚本失败 {script_name}: {e}")
                return False
        return False

    @staticmethod
    def _handle_lua_script_params(args: Tuple[Any, ...]) -> List:
        """
        处理 Lua 脚本参数 (dict/list 转为 JSON 字符串)

        :param args: 原始参数元组
        :return: 处理后的参数列表
        """
        data: List = []
        for item in args:
            if isinstance(item, (dict, list)):
                data.append(json.dumps(item))
            elif isinstance(item, (int, str)):
                data.append(item)
            else:
                logger.warning(f"不支持的参数类型: {type(item)}, 已跳过")
                continue
        return data

    @staticmethod
    def _handle_lua_script_result(result: Any) -> Any:
        """
        处理 Lua 脚本执行结果 (bytes -> str)

        :param result: 原始结果
        :return: 处理后的结果
        """
        if isinstance(result, bytes):
            return result.decode("utf-8")
        elif isinstance(result, list):
            return [
                r.decode("utf-8") if isinstance(r, bytes) else r
                for r in result
            ]
        elif isinstance(result, bool):
            return result
        return result


# ---- 模块级单例访问入口 ----

_instances: Dict[int, RedisClient] = {}
_lock = asyncio.Lock()


async def get_redis_client(db: int = 0) -> RedisClient:
    """
    获取 RedisClient 单例 (带重连、Lua 脚本等封装方法)

    :param db: Redis 数据库编号, 默认 0 (业务缓存)
    :return: RedisClient 实例
    """
    if db in _instances:
        return _instances[db]

    async with _lock:
        if db in _instances:
            return _instances[db]

        logger.info(f"初始化 RedisClient: host={_REDIS_HOST}, port={_REDIS_PORT}, db={db}")
        client = RedisClient(
            host=_REDIS_HOST,
            port=_REDIS_PORT,
            db=db,
            password=_REDIS_PASSWORD,
        )
        await client._init_pool()
        _instances[db] = client
        return client


async def get_redis(db: int = 0) -> AIORedis:
    """
    获取 Redis 原生连接 (向后兼容, 直接使用 aioredis.Redis API)

    :param db: Redis 数据库编号, 默认 0 (业务缓存)
    :return: aioredis.Redis 实例
    """
    client = await get_redis_client(db)
    return await client.get_conn()



