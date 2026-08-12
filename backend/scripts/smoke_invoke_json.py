#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: scripts/smoke_invoke_json.py
# @Author: 万思磊
# @Date: 2026/8/12
# @Desc: 一次性冒烟脚本 - 验证 _invoke_json 在真实 DeepSeek API 上的 json_mode 链路是否根除了
#        "Thinking mode does not support this tool_choice" 错误，并观察 plain ainvoke 兜底/二次纠错是否触发。

# isort: off
import argparse
import asyncio
import contextlib
import ctypes
import os
import sys
import time
from pathlib import Path

# 自举 backend 根目录到 sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 预加载 C-SDK (与 rerun_task.py 一致, 避免与 jieba 的堆分配器冲突)
with contextlib.suppress(OSError):
    ctypes.CDLL(os.environ.get("WEWORK_SDK_LIB_PATH", "./lib/libWeWorkFinanceSdk_C.so"))
# isort: on

from app.core.config import settings  # noqa: E402
from app.services.chat_analysis_report import ChatAnalysisReportService  # noqa: E402
from app.agents.chat_analysis_report.prompts import (  # noqa: E402
    INTENT_CLASSIFY_PROMPT,
    SYSTEM_PROMPT,
)
from app.agents.chat_analysis_report.schemas import (
    IntentClassificationResult,
)  # noqa: E402
from utils.logger_setup import logger  # noqa: E402


SAMPLE_TRANSCRIPT = """
===== 群: 冒烟测试群 (smoke-room-001) =====
[m_smoke_001] 2026-08-10 09:15:23 张三(3): 你好，请问下今天白菜多少钱一斤？
[m_smoke_002] 2026-08-10 09:16:01 张三(3): 我要订 50 斤
[m_smoke_003] 2026-08-10 09:20:45 客服小李(2): 您好，白菜今天 1.5 元/斤，50 斤可以给您 9 折
[m_smoke_004] 2026-08-10 09:21:10 张三(3): 好的，谢谢啦
[m_smoke_005] 2026-08-10 09:25:00 张三(3): [表情]
"""


def _override_model_if_requested(model_override: str) -> None:
    """
    若用户显式指定 --model，覆盖 settings.LLM_MODEL，并清空 LLMClient 单例缓存。
    需要 LLMClient 已被 import 后调用。

    :param model_override: 模型名（如 deepseek-v4-flash）；为空时不动
    :type model_override: str
    :return: None
    :rtype: None
    """
    if not model_override:
        return
    from app.core import llm_client as llm_client_module

    settings.LLM_MODEL = model_override
    llm_client_module._LLM_MODEL = model_override
    # 清空单例，强制按新 model 重建
    llm_client_module.LLMClient._instances.clear()
    llm_client_module._instances.clear()
    logger.info(f"smoke: 已覆盖 LLM_MODEL={model_override} 并清空 LLMClient 单例缓存")


async def _smoke() -> int:
    """
    冒烟主流程。

    :return: 进程退出码（0=成功，1=失败）
    :rtype: int
    """
    parser = argparse.ArgumentParser(description="smoke_invoke_json - 验证 _invoke_json json_mode 链路")
    parser.add_argument(
        "--model",
        default="",
        help="覆盖 LLM_MODEL（如 deepseek-v4-flash）；不指定则用 .env 的默认值",
    )
    args = parser.parse_args()
    _override_model_if_requested(args.model)

    logger.info(
        f"smoke: 启动 base_url={settings.LLM_BASE_URL} model={settings.LLM_MODEL} timeout={settings.LLM_REQUEST_TIMEOUT}s"
    )

    service = ChatAnalysisReportService(db=None)
    user_prompt = f"{INTENT_CLASSIFY_PROMPT}\n\n{SAMPLE_TRANSCRIPT}"

    start = time.monotonic()
    try:
        result = await service._invoke_json(SYSTEM_PROMPT, user_prompt, IntentClassificationResult)
    except Exception as exc:
        elapsed = time.monotonic() - start
        msg = str(exc)
        logger.error(f"smoke: _invoke_json 失败 elapsed={elapsed:.2f}s error_type={type(exc).__name__} error={msg}")
        if "Thinking mode does not support this tool_choice" in msg:
            logger.error("smoke: ❌ 仍触发 thinking mode + tool_choice 不兼容（修复未生效）")
        else:
            logger.error("smoke: ❌ 其它异常（看上文 stack）")
        return 1

    elapsed = time.monotonic() - start
    logger.info(f"smoke: ✅ _invoke_json 成功 elapsed={elapsed:.2f}s items_count={len(result.items)}")
    for item in result.items[:10]:
        logger.info(f"smoke:   msgid={item.msgid} intent={item.intent} reason={item.reason}")
    return 0


def main() -> None:
    """
    CLI 入口。

    :return: None
    :rtype: None
    """
    exit_code = asyncio.run(_smoke())
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
