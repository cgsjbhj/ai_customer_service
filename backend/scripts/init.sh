#!/usr/bin/env bash
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: init.sh
# @Author: 金松
# @Date: 2026/7/24
# @Desc: 数据库初始化脚本 — alembic 迁移 + 初始管理员数据
#
# 用法:
#   1. K8s initContainer 自动调用（每次 Pod 启动时执行）
#   2. 手动执行: cd backend && sh scripts/init.sh
#
# 幂等性:
#   - alembic upgrade head: 检查 alembic_version 表，已应用的迁移自动跳过
#   - python -m scripts.seed: 检查 admin 角色/用户是否已存在，存在则跳过
#
# set -e: 任一步骤失败则终止，Pod 不会启动

set -euo pipefail

echo "=========================================="
echo "  数据库初始化开始"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="

# ── 1. 数据库迁移 ──
echo ""
echo "📌 [1/2] 执行数据库迁移 (alembic upgrade head)..."
.venv/bin/alembic upgrade head
echo "✅ 数据库迁移完成"

# ── 2. 初始种子数据 ──
echo ""
echo "📌 [2/2] 初始化种子数据 (admin 角色 + admin 用户)..."
.venv/bin/python -m scripts.seed
echo "✅ 种子数据初始化完成"

echo ""
echo "=========================================="
echo "  数据库初始化完成"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="
