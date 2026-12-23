"""任务创建工具。

主 Agent 通过此工具创建新的分析任务，可设置前置依赖关系。
底层调用 TaskStore.create()。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from tradingcc.agent_loop.tool import Tool
from tradingcc.task_system.task import Task, TaskStore

logger = logging.getLogger(__name__)


class CreateTaskTool(Tool):
    """创建一个新的分析任务。"""

    def __init__(self, store: TaskStore) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "create_task"

    @property
    def description(self) -> str:
        return (
            "创建一个新的分析任务。"
            "需要提供任务 ID 和主题，可选描述和前置依赖任务列表。"
            "前置依赖（blocked_by）中的任务全部完成后，该任务才能被认领。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "任务 ID（唯一标识，不可重复）",
                },
                "subject": {
                    "type": "string",
                    "description": "任务主题（简短描述）",
                },
                "description": {
                    "type": "string",
                    "description": "任务详细描述（可选）",
                },
                "blocked_by": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "前置依赖任务 ID 列表（可选，这些任务完成后才能认领本任务）",
                },
            },
            "required": ["task_id", "subject"],
        }

    def execute(
        self,
        task_id: str = "",
        subject: str = "",
        description: str = "",
        blocked_by: List[str] = None,
    ) -> str:
        if not task_id or not subject:
            return "错误: task_id 和 subject 为必填参数"

        try:
            task = self._store.create(
                Task(
                    id=task_id,
                    subject=subject,
                    description=description,
                    blocked_by=list(blocked_by or []),
                )
            )
        except ValueError as e:
            return f"创建失败: {e}"

        dep_info = f"，依赖: {task.blocked_by}" if task.blocked_by else ""
        logger.info(f"[CreateTaskTool] 创建任务 {task_id}: {subject}")
        return f"[{task_id}] 创建成功: {subject}{dep_info}"
