#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: compile_proto.py
# @Author: 金松
# @Date: 2026/7/9
# @Desc: Protobuf 编译脚本 - 基于 grpc_tools.protoc 将 proto/ 下的 .proto 编译为 _pb2.py, 输出到 proto/ 目录
# 用法: cd backend && uv run python scripts/compile_proto.py

from pathlib import Path
from typing import List

from grpc_tools import protoc

# backend/ 目录 (脚本位于 backend/scripts/, 上溯一级)
BACKEND_DIR: Path = Path(__file__).resolve().parent.parent
# proto 源文件与生成产物所在目录
PROTO_DIR: Path = BACKEND_DIR / "proto"


def _collect_proto_files() -> List[Path]:
    """
    收集 proto/ 目录下所有 .proto 文件 (按文件名排序, 保证编译顺序稳定)

    :return: .proto 文件绝对路径列表
    :rtype: List[Path]
    :raises RuntimeError: 未找到任何 .proto 文件时抛出
    """
    proto_files = sorted(PROTO_DIR.glob("*.proto"))
    if not proto_files:
        raise RuntimeError(f"未在 {PROTO_DIR} 下找到任何 .proto 文件")
    return proto_files


def compile_protos() -> None:
    """
    编译 proto/ 下所有 .proto 文件, 生成 _pb2.py 输出到 proto/ 目录

    以 backend/ 作为 protoc 的导入根目录与 Python 输出根目录,
    使生成模块的导入路径为 proto.xxx_pb2。

    :raises RuntimeError: protoc 返回非零退出码时抛出
    """
    proto_files = _collect_proto_files()
    args = [
        "grpc_tools.protoc",  # argv[0], 仅占位
        f"-I{BACKEND_DIR}",
        f"--python_out={BACKEND_DIR}",
        *[str(p.relative_to(BACKEND_DIR)) for p in proto_files],
    ]

    # protoc.main 返回 int 退出码: 0 表示成功
    return_code: int = protoc.main(args)
    if return_code != 0:
        raise RuntimeError(f"protobuf 编译失败, grpc_tools.protoc 退出码={return_code}")


if __name__ == "__main__":
    compile_protos()
    print("✅ protobuf 编译完成")
