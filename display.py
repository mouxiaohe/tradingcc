"""Rich 终端渲染模块。

使用 Rich 库提供格式化的终端输出：
- AI 响应的 Markdown 渲染和面板展示
- 工具调用和结果的样式化输出
"""

from __future__ import annotations

import io
import logging
import sys
from typing import Dict

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text

logger = logging.getLogger(__name__)


def _make_console() -> Console:
    """创建 Console 实例，Windows 下确保 UTF-8 输出。"""
    if sys.platform == "win32":
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            elif not isinstance(sys.stdout, io.TextIOWrapper):
                pass
        except Exception:
            pass
    return Console(highlight=False)


console = _make_console()


def render_ai_response(response: str) -> None:
    """渲染 AI 响应：去除报告标记，以 Markdown 格式在面板中展示。

    Args:
        response: AI 的原始响应文本（可能包含 [REPORT:...] 标记）。
    """
    from tradingcc.agent_loop.context import strip_report_markers

    clean_text = strip_report_markers(response)

    if not clean_text.strip():
        return

    md = Markdown(clean_text)
    panel = Panel(
        md,
        title="AI 分析",
        border_style="cyan",
        padding=(1, 2),
        title_align="left",
    )
    console.print(panel)


def render_tool_call(name: str, args: Dict[str, object]) -> None:
    """渲染工具调用。

    Args:
        name: 工具名称。
        args: 工具参数字典。
    """
    args_str = ", ".join(f"{k}={v}" for k, v in args.items())
    if len(args_str) > 120:
        args_str = args_str[:117] + "..."

    text = Text()
    text.append("  > ", style="dim")
    text.append(name, style="bold cyan")
    text.append(f"({args_str})", style="dim")
    console.print(text)


def render_tool_result(name: str, content: str, is_error: bool) -> None:
    """渲染工具执行结果。

    Args:
        name: 工具名称。
        content: 工具返回的内容。
        is_error: 是否为错误。
    """
    preview = content[:300].replace("\n", " ")
    if len(content) > 300:
        preview += "..."

    text = Text()
    if is_error:
        text.append("  [错误] ", style="bold red")
        text.append(preview, style="red")
    else:
        text.append("  [完成] ", style="dim green")
        text.append(preview, style="dim")
    console.print(text)
