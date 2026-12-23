"""TodoWrite 工具：主 Agent 任务规划与追踪。

主 Agent 接到分析任务后，先调用 todo_write 列出执行步骤，
手动规划执行顺序（替代 LangGraph 的固定边）。
每完成一步，更新 todo 状态，保持对整体进度的感知。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from tradingcc.agent_loop.tool import Tool

logger = logging.getLogger(__name__)


@dataclass
class TodoItem:
    """单个待办事项。"""

    description: str
    status: str = "pending"  # pending | in_progress | completed | cancelled | blocked

    def to_dict(self) -> Dict[str, str]:
        return {"description": self.description, "status": self.status}


@dataclass
class TodoStore:
    """待办事项存储。

    管理主 Agent 的任务规划列表，支持创建、更新、查询。
    """

    items: List[TodoItem] = field(default_factory=list)

    def set_todos(self, todos: List[Dict[str, str]]) -> None:
        """设置完整的待办列表（覆盖现有列表）。

        Args:
            todos: [{"description": "...", "status": "pending|in_progress|completed|cancelled|blocked"}, ...]
        """
        self.items = []
        for todo in todos:
            desc = todo.get("description", "")
            status = todo.get("status", "pending")
            if status not in ("pending", "in_progress", "completed", "cancelled", "blocked"):
                status = "pending"
            if desc:
                self.items.append(TodoItem(description=desc, status=status))
        logger.info(f"[TodoStore] 设置 {len(self.items)} 个待办事项")

    def update_todos(self, updates: List[Dict[str, str]]) -> None:
        """更新现有待办事项的状态。

        按 description 匹配，更新 status。如果 description 不存在则新增。

        Args:
            updates: [{"description": "...", "status": "..."}, ...]
        """
        for update in updates:
            desc = update.get("description", "")
            status = update.get("status", "pending")
            if not desc:
                continue

            found = False
            for item in self.items:
                if item.description == desc:
                    item.status = status
                    found = True
                    break

            if not found:
                if status not in ("pending", "in_progress", "completed", "cancelled", "blocked"):
                    status = "pending"
                self.items.append(TodoItem(description=desc, status=status))

        logger.info(f"[TodoStore] 更新后 {len(self.items)} 个待办事项")

    def to_display(self) -> str:
        """生成待办列表的文本展示（用于注入系统提示词）。"""
        if not self.items:
            return "（暂无待办事项）"

        lines = []
        for i, item in enumerate(self.items, 1):
            status_icon = {
                "pending": "[ ]",
                "in_progress": "[→]",
                "completed": "[x]",
                "cancelled": "[-]",
                "blocked": "[!]",
            }.get(item.status, "[ ]")
            lines.append(f"{i}. {status_icon} {item.description}")

        return "\n".join(lines)

    def to_dict(self) -> List[Dict[str, str]]:
        """导出为字典列表。"""
        return [item.to_dict() for item in self.items]

    @property
    def completed_count(self) -> int:
        return sum(1 for item in self.items if item.status == "completed")

    @property
    def total_count(self) -> int:
        return len(self.items)

    @property
    def is_all_done(self) -> bool:
        """所有待办是否已完成或取消。"""
        return all(item.status in ("completed", "cancelled") for item in self.items) if self.items else False

    def list_items(self) -> List[TodoItem]:
        """返回待办事项列表（TodoItem 对象列表）。"""
        return list(self.items)


class TodoWriteTool(Tool):
    """任务规划与追踪工具。

    主 Agent 使用此工具创建和更新待办事项列表，
    规划分析任务的执行顺序，追踪完成进度。
    """

    def __init__(self, todo_store: TodoStore) -> None:
        self._store = todo_store

    @property
    def name(self) -> str:
        return "todo_write"

    @property
    def description(self) -> str:
        return (
            "创建或更新待办事项列表，用于规划任务执行顺序和追踪进度。\n"
            "接到分析任务后，应先调用此工具列出所有分析步骤，然后逐步执行。\n"
            "每完成一步，更新对应待办的状态为 completed。\n"
            "状态可选: pending（待处理）、in_progress（进行中）、completed（已完成）、cancelled（已取消）、blocked（被阻塞）。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "description": "待办事项列表。每个待办包含 description 和 status。",
                    "items": {
                        "type": "object",
                        "properties": {
                            "description": {
                                "type": "string",
                                "description": "待办事项描述",
                            },
                            "status": {
                                "type": "string",
                                "description": "状态: pending/in_progress/completed/cancelled/blocked",
                                "enum": ["pending", "in_progress", "completed", "cancelled", "blocked"],
                            },
                        },
                        "required": ["description", "status"],
                    },
                },
            },
            "required": ["todos"],
        }

    def execute(self, todos: List[Dict[str, str]]) -> str:
        """设置或更新待办事项。

        逻辑：
        - 如果待办列表为空，直接设置
        - 如果待办列表非空，按 description 匹配更新 status，新 description 则追加

        Args:
            todos: 待办事项列表。

        Returns:
            确认信息，包含当前待办状态。
        """
        if not todos:
            return "待办列表为空，请提供至少一个待办事项。"

        if not self._store.items:
            self._store.set_todos(todos)
            action = "创建"
        else:
            self._store.update_todos(todos)
            action = "更新"

        completed = self._store.completed_count
        total = self._store.total_count
        display = self._store.to_display()

        return (
            f"待办事项已{action}。\n"
            f"进度: {completed}/{total} 已完成\n\n"
            f"当前待办列表:\n{display}"
        )
