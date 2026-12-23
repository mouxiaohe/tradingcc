"""任务认领工具（带文件锁）。

主 Agent 或子 Agent 通过此工具认领一个待执行任务。
底层调用 TaskStore.claim_task()，使用 portalocker 独占锁保证原子性。
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool
from tradingcc.task_system.task import TaskStore

logger = logging.getLogger(__name__)

RESULT_MESSAGES = {
    "ok": "认领成功",
    "not_found": "认领失败：任务不存在",
    "not_pending": "认领失败：任务状态不是 pending（可能已被认领或完成）",
    "blocked": "认领失败：前置依赖任务尚未全部完成",
    "locked": "认领失败：任务文件被其他进程锁定，请稍后重试",
}


class ClaimTaskTool(Tool):
    """认领一个待执行的任务。

    使用文件级独占锁保证多进程并发下仅一个 Agent 能成功认领。
    """

    def __init__(self, store: TaskStore) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "claim_task"

    @property
    def description(self) -> str:
        return (
            "认领一个待执行的任务。"
            "需要提供任务 ID 和 Agent ID。"
            "任务必须处于 pending 状态且前置依赖已全部完成。"
            "使用文件锁保证并发安全，同一任务仅能被一个 Agent 认领。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "要认领的任务 ID",
                },
                "agent_id": {
                    "type": "string",
                    "description": "认领者的 Agent 标识",
                },
            },
            "required": ["task_id", "agent_id"],
        }

    def execute(self, task_id: str = "", agent_id: str = "") -> str:
        """执行任务认领。

        Args:
            task_id: 任务 ID。
            agent_id: 认领者标识。

        Returns:
            认领结果描述。
        """
        if not task_id or not agent_id:
            return "错误: task_id 和 agent_id 均为必填参数"

        result = self._store.claim_task(task_id, agent_id)
        msg = RESULT_MESSAGES.get(result, f"未知结果: {result}")
        logger.info(f"[ClaimTaskTool] {agent_id} claim {task_id}: {result}")
        return f"[{task_id}] {msg}"
