#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scheduler/file_cleanup/__init__.py
# @Author: 金松
# @Date: 2026/8/3
# @Desc: 文件资产兜底清理模块 — 定时扫描 pending_delete_at 超时未清理的 file_record 并重试

__all__ = ["cleanup_pending_file_records"]
