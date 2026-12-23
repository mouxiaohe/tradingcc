"""后台任务工具：让模型自主决定是否后台执行任务。

提供两个工具：
- run_background_task: 提交后台任务
- get_background_result: 查询后台任务结果
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from tradingcc.agent_loop.tool import Tool
from tradingcc.scheduler.background import BackgroundTaskManager

logger = logging.getLogger(__name__)


class RunBackgroundTaskTool(Tool):
    """提交后台任务工具。

    让模型自主决定是否将耗时任务放到后台执行，
    不阻塞当前对话流程。
    """

    def __init__(self, manager: BackgroundTaskManager) -> None:
        self._manager = manager

    @property
    def name(self) -> str:
        return "run_background_task"

    @property
    def description(self) -> str:
        available_funcs = ", ".join(self._manager.function_registry.list()) or "(无)"
        return (
            "在后台执行耗时任务（如数据获取、批量计算），不阻塞当前对话。\n"
            "返回 task_id，可通过 get_background_result 查询结果。\n"
            "适用于：不需要立即返回结果、可以异步完成的任务。\n\n"
            f"可后台执行的函数: {available_funcs}"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_name": {
                    "type": "string",
                    "description": "任务名称（描述性，便于后续查询）",
                },
                "function_name": {
                    "type": "string",
                    "description": "要执行的函数名（需在已注册函数表中）",
                },
                "args": {
                    "type": "array",
                    "description": "函数参数列表",
                    "items": {},
                },
            },
            "required": ["task_name", "function_name"],
        }

    def execute(
        self,
        task_name: str,
        function_name: str,
        args: Optional[List] = None,
        **kwargs,
    ) -> str:
        try:
            task_id = self._manager.submit_by_name(
                task_name=task_name,
                function_name=function_name,
                args=args,
            )
            return (
                f"后台任务已提交。\n"
                f"task_id: {task_id}\n"
                f"任务名: {task_name}\n"
                f"函数: {function_name}\n"
                f"可使用 get_background_result(task_id=\"{task_id}\") 查询结果。"
            )
        except ValueError as e:
            return f"错误: {e}"


class GetBackgroundResultTool(Tool):
    """查询后台任务结果工具。"""

    def __init__(self, manager: BackgroundTaskManager) -> None:
        self._manager = manager

    @property
    def name(self) -> str:
        return "get_background_result"

    @property
    def description(self) -> str:
        return (
            "查询后台任务的执行状态和结果。\n"
            "返回任务当前状态（pending/running/completed/failed）及结果或错误信息。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "后台任务 ID",
                },
            },
            "required": ["task_id"],
        }

    def execute(self, task_id: str, **kwargs) -> str:
        task = self._manager.get_task(task_id)
        if task is None:
            return f"错误: 任务 '{task_id}' 不存在"

        status_labels = {
            "pending": "等待执行",
            "running": "执行中",
            "completed": "已完成",
            "failed": "失败",
        }
        label = status_labels.get(task.status, task.status)

        lines = [
            f"任务 ID: {task.id}",
            f"任务名: {task.name}",
            f"状态: {label}",
            f"创建时间: {task.created_at}",
        ]

        if task.status == "completed":
            lines.append(f"完成时间: {task.completed_at}")
            result_str = str(task.result)
            if len(result_str) > 500:
                result_str = result_str[:500] + "...(已截断)"
            lines.append(f"结果:\n{result_str}")
        elif task.status == "failed":
            lines.append(f"完成时间: {task.completed_at}")
            lines.append(f"错误: {task.error}")

        return "\n".join(lines)


class ListBackgroundTasksTool(Tool):
    """列出所有后台任务工具。"""

    def __init__(self, manager: BackgroundTaskManager) -> None:
        self._manager = manager

    @property
    def name(self) -> str:
        return "list_background_tasks"

    @property
    def description(self) -> str:
        return "列出所有后台任务及其状态。可选按状态过滤。"

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "按状态过滤（pending/running/completed/failed），留空则列出全部",
                    "enum": ["pending", "running", "completed", "failed"],
                },
            },
        }

    def execute(self, status: Optional[str] = None, **kwargs) -> str:
        tasks = self._manager.list_tasks(status_filter=status)

        if not tasks:
            return "无后台任务" if not status else f"无 '{status}' 状态的后台任务"

        lines = [f"共 {len(tasks)} 个任务:"]
        for task in tasks:
            lines.append(f"  - [{task.status}] {task.id}: {task.name}")

        return "\n".join(lines)
