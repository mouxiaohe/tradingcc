"""Hook 注册表模块。

提供 HookRegistry 类，支持按事件名注册多个回调函数，
在 agent_loop 的关键节点自动触发，实现记忆系统和任务系统的可扩展集成。

支持的事件：
- on_turn_start: 每轮对话开始（user_input, context）
- on_before_llm: LLM 调用前（messages, context）
- on_after_llm: LLM 返回后（response, context）
- on_before_tool: 工具执行前（tool_name, tool_args, context）
- on_after_tool: 工具执行后（tool_name, tool_args, result, context）
- on_turn_end: 每轮对话结束（response, context）
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class HookRegistry:
    """Hook 注册表，支持按事件名注册多个回调。

    handler 签名统一为 ``def handler(**kwargs) -> None``（只读观察）。
    fire() 捕获单个 handler 异常并记录日志，不中断后续 handler 执行。
    """

    def __init__(self) -> None:
        self._hooks: Dict[str, List[Callable]] = defaultdict(list)

    def register(self, event: str, handler: Callable) -> None:
        """注册一个 handler 到指定事件。

        Args:
            event: 事件名（如 "on_turn_start"）。
            handler: 回调函数，接收 **kwargs。
        """
        self._hooks[event].append(handler)
        logger.debug(f"[HookRegistry] 注册 {event}: {handler.__name__}")

    def fire(self, event: str, **kwargs) -> None:
        """触发指定事件的所有 handler。

        按注册顺序依次调用。单个 handler 异常不中断其他 handler。

        Args:
            event: 事件名。
            **kwargs: 传递给 handler 的参数。
        """
        for handler in self._hooks.get(event, []):
            try:
                handler(**kwargs)
            except Exception as e:
                logger.warning(
                    f"[HookRegistry] {event} handler '{handler.__name__}' 异常: {e}"
                )

    def clear(self, event: Optional[str] = None) -> None:
        """清除 hook。

        Args:
            event: 事件名。None 则清除全部。
        """
        if event is None:
            self._hooks.clear()
        else:
            self._hooks.pop(event, None)

    def list_events(self) -> List[str]:
        """列出所有已注册事件名。"""
        return [e for e, handlers in self._hooks.items() if handlers]

    def handler_count(self, event: Optional[str] = None) -> int:
        """返回 handler 数量。event=None 返回总数。"""
        if event is not None:
            return len(self._hooks.get(event, []))
        return sum(len(h) for h in self._hooks.values())
