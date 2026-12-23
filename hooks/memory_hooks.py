"""记忆系统 Hook handlers。

提供记忆提取的 Hook 处理器，
注册到 HookRegistry 后在对话流程中自动触发。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def create_memory_extraction_hook(
    llm: Any,
    memory_store: Any,
) -> callable:
    """创建记忆提取 hook handler（注册到 on_turn_end）。

    每轮对话结束后自动从对话历史中提取长期记忆。

    Args:
        llm: LLM 实例。
        memory_store: MemoryStore 实例。

    Returns:
        hook handler 函数。
    """

    def memory_extraction_hook(**kwargs) -> None:
        context = kwargs.get("context")
        conversation = kwargs.get("conversation")
        if context is None or conversation is None:
            return

        try:
            from tradingcc.memory.extractor import MemoryExtractor

            extractor = MemoryExtractor(llm, context, memory_store)
            saved = extractor.extract(conversation)
            if saved:
                from tradingcc.display import console
                from rich.text import Text

                text = Text()
                text.append("  [记忆已保存] ", style="bold cyan")
                text.append(", ".join(saved), style="cyan")
                console.print(text)
            else:
                logger.debug("[memory_hook] 本轮无可提取的长期规律")
        except Exception as e:
            logger.warning(f"[memory_hook] 记忆提取失败: {e}")

    return memory_extraction_hook
