"""任务系统 Hook handlers。

提供任务进度追踪和状态展示的 Hook 处理器，
注册到 HookRegistry 后在对话流程中自动触发。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def create_task_progress_hook(task_store: Any) -> callable:
    """创建任务进度 hook handler（注册到 on_after_tool）。

    监听 create_task/claim_task/complete_task 工具调用，
    打印任务进度摘要。

    Args:
        task_store: TaskStore 实例。

    Returns:
        hook handler 函数。
    """

    _TASK_TOOLS = {"create_task", "claim_task", "complete_task"}

    def task_progress_hook(**kwargs) -> None:
        tool_name = kwargs.get("tool_name", "")
        if tool_name not in _TASK_TOOLS:
            return

        tasks = task_store.list()
        if not tasks:
            return

        total = len(tasks)
        completed = sum(1 for t in tasks if t.status == "completed")
        in_progress = sum(1 for t in tasks if t.status == "in_progress")

        from tradingcc.display import console
        from rich.text import Text

        text = Text()
        text.append(f"  [任务进度] ", style="dim")
        text.append(f"{completed}/{total} 已完成", style="green" if completed else "dim")
        if in_progress > 0:
            text.append(f", {in_progress} 执行中", style="yellow")
        console.print(text)

    return task_progress_hook


def create_task_status_hook(task_store: Any) -> callable:
    """创建任务状态 hook handler（注册到 on_turn_end）。

    每轮结束后检查任务系统状态，如有未完成的任务则显示进度。

    Args:
        task_store: TaskStore 实例。

    Returns:
        hook handler 函数。
    """

    def task_status_hook(**kwargs) -> None:
        tasks = task_store.list()
        if not tasks:
            return

        total = len(tasks)
        completed = sum(1 for t in tasks if t.status == "completed")

        if completed == total:
            return

        from tradingcc.display import console
        from rich.text import Text

        pending = [t for t in tasks if t.status == "pending"]
        in_progress = [t for t in tasks if t.status == "in_progress"]

        text = Text()
        text.append("  [任务系统] ", style="dim cyan")
        text.append(f"{completed}/{total} 完成", style="green")

        if in_progress:
            names = ", ".join(t.id for t in in_progress)
            text.append(f" | 执行中: {names}", style="yellow")
        if pending:
            ready = [
                t for t in pending if not t.blocked_by or all(
                    dep.status == "completed"
                    for dep in (task_store.get(d) for d in t.blocked_by)
                    if dep is not None
                )
            ]
            if ready:
                names = ", ".join(t.id for t in ready)
                text.append(f" | 可认领: {names}", style="cyan")

        console.print(text)

    return task_status_hook
