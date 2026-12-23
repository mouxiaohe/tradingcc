"""任务列表工具。

主 Agent 通过此工具查看当前所有任务的状态。
底层调用 TaskStore.list()。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from tradingcc.agent_loop.tool import Tool
from tradingcc.task_system.task import TaskStore

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "pending": "待执行",
    "in_progress": "执行中",
    "completed": "已完成",
    "cancelled": "已取消",
}


class ListTasksTool(Tool):
    """查看所有任务及其状态。"""

    def __init__(self, store: TaskStore) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "list_tasks"

    @property
    def description(self) -> str:
        return (
            "查看所有任务及其状态。"
            "可按状态过滤（pending/in_progress/completed）。"
            "返回任务 ID、主题、状态、认领者和依赖信息。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status_filter": {
                    "type": "string",
                    "description": "按状态过滤（pending/in_progress/completed），留空则显示全部",
                },
            },
        }

    def execute(self, status_filter: Optional[str] = None) -> str:
        tasks = self._store.list(status_filter=status_filter)

        if not tasks:
            filter_info = f"（状态={status_filter}）" if status_filter else ""
            return f"暂无任务{filter_info}"

        lines = [f"共 {len(tasks)} 个任务:"]
        for t in tasks:
            status = STATUS_LABELS.get(t.status, t.status)
            owner = f"，认领者: {t.owner}" if t.owner else ""
            dep = f"，依赖: {', '.join(t.blocked_by)}" if t.blocked_by else ""
            lines.append(f"  [{t.id}] {t.subject} — {status}{owner}{dep}")

        logger.info(f"[ListTasksTool] 列出 {len(tasks)} 个任务")
        return "\n".join(lines)
