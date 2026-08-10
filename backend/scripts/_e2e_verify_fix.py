#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: _e2e_verify_fix.py
# @Author: 金松
# @Date: 2026/7/27
# @Desc: welcome-notice-and-history-aware-prompt 接口测试
#       验证: (1) 欢迎语经 WS auth 帧 data.welcome 下发 (Bug1 后端侧)
#             (2) 多轮记忆修复 - 连发两问, 第二问"我刚刚问了什么问题"应回忆上文 (Bug2)

import asyncio
import os
import sys
from uuid import uuid4

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ENV", "development")

import msgpack
import websockets
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.user import User
from app.utils.security import create_access_token

WS_URL = "ws://127.0.0.1:8000/ws/chat"
RECV_TIMEOUT = 120  # LLM 首响应 + 检索可能较慢


async def pick_user() -> User:
    """
    挑一个未删除用户作为测试主体 (直接签发 token, 绕过登录密码)
    :return: 用户 ORM
    :rtype: User
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.is_deleted == 0).limit(1))
        user = result.scalar_one_or_none()
    if user is None:
        raise RuntimeError("DB 无可用用户, 请先注册/登录产生用户")
    return user


async def recv_env(ws) -> dict:
    raw = await asyncio.wait_for(ws.recv(), timeout=RECV_TIMEOUT)
    return msgpack.unpackb(raw, raw=False, strict_map_key=False)


async def send_msg(ws, payload: dict) -> None:
    await ws.send(msgpack.packb(payload, use_bin_type=True))


async def main() -> None:
    user = await pick_user()
    # WS 握手仅校验 access (type/device_id/session 由 WS 各自语义决定), 这里补 device_id 满足签名要求
    token = create_access_token(subject=str(user.id), device_id=str(uuid4()))
    print(f"[token] user_id={user.id} username={user.username}")

    async with websockets.connect(WS_URL, max_size=2**24) as ws:
        # --- Bug1 后端侧: welcome 经 auth 帧 data.welcome 下发 ---
        await send_msg(ws, {"type": "auth", "token": token, "v": 1})
        auth_env = await recv_env(ws)
        welcome = (auth_env.get("data") or {}).get("welcome", "")
        print(f"[auth] code={auth_env.get('code')} welcome={welcome!r}")
        assert auth_env.get("code") == 0, f"auth 失败: {auth_env}"
        assert welcome, "welcome 为空 (Bug1 后端侧未下发)"
        print("[PASS] Bug1 后端侧: welcome 非空下发")

        # --- Bug2: 多轮记忆 ---
        # Q1: 任意业务问句 (修复后无论命中知识库与否, 不影响 Q2 回忆)
        await send_msg(ws, {"type": "message", "content": "红冲是什么意思", "msg_id": "m1", "v": 1})
        r1 = await recv_env(ws)
        a1 = (r1.get("data") or {}).get("answer", "")
        print(f"[Q1] 红冲是什么意思\n[A1] {a1}")
        assert r1.get("code") == 0, f"Q1 reply 失败: {r1}"

        # Q2: 回忆上文 (修复前 generate_node else 硬分支强制转人工 -> 回答"暂未收录")
        await send_msg(
            ws,
            {
                "type": "message",
                "content": "我刚刚问了什么问题",
                "msg_id": "m2",
                "v": 1,
            },
        )
        r2 = await recv_env(ws)
        a2 = (r2.get("data") or {}).get("answer", "")
        print(f"[Q2] 我刚刚问了什么问题\n[A2] {a2}")
        assert r2.get("code") == 0, f"Q2 reply 失败: {r2}"

        punt_phrases = [
            "暂未收录",
            "转接人工",
            "转人工",
            "无法回答",
            "暂时无法回答",
            "未收录该问题",
        ]
        hit_recall = "红冲" in a2
        no_punt = not any(p in a2 for p in punt_phrases)
        print(f"[verify] 回忆命中'红冲'={hit_recall} 未踢皮球={no_punt}")
        assert hit_recall, f"Bug2 未修复: Q2 未回忆上文, answer={a2!r}"
        assert no_punt, f"Bug2 未修复: Q2 仍踢皮球转人工, answer={a2!r}"
        print("[PASS] Bug2: 多轮记忆正常, Q2 回忆上文且未踢皮球")

    print("\n=== 接口测试全部通过 ===")


if __name__ == "__main__":
    asyncio.run(main())
