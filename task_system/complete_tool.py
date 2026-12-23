"""任务完成工具（依赖解锁）。

主 Agent 或子 Agent 通过此工具完成一个已认领的任务。
底层调用 TaskStore.complete_task()，使用 portalocker 独占锁保证原子性，
完成后自动扫描依赖该任务的下游任务并报告解锁情况。
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool
from tradingcc.task_system.task import TaskStore

logger = logging.getLogger(__name__)

STATUS_MESSAGES = {
    "ok": "完成成功",
    "not_found": "完成失败：任务不存在",
    "not_in_progress": "完成失败：任务状态不是 in_progress",
    "wrong_owner": "完成失败：你不是该任务的认领者",
    "locked": "完成失败：任务文件被其他进程锁定，请稍后重试",
}


class CompleteTaskTool(Tool):
    """完成一个已认领的任务，并检查依赖解锁。"""

    def __init__(self, store: TaskStore) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "complete_task"

    @property
    def description(self) -> str:
        return (
            "完成一个已认领的任务。"
            "需要提供任务 ID、Agent ID 和结果文本。"
            "任务必须处于 in_progress 状态且你是认领者。"
            "完成后会自动扫描依赖该任务的下游任务，报告哪些已解除阻塞。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "要完成的任务 ID",
                },
                "agent_id": {
                    "type": "string",
                    "description": "完成者的 Agent 标识（必须与认领者一致）",
                },
                "result": {
                    "type": "string",
                    "description": "任务完成结果文本",
                },
            },
            "required": ["task_id", "agent_id", "result"],
        }

    def execute(
        self, task_id: str = "", agent_id: str = "", result: str = ""
    ) -> str:
        """执行任务完成。

        Args:
            task_id: 任务 ID。
            agent_id: 完成者标识。
            result: 结果文本。

        Returns:
            完成结果描述（含解锁信息）。
        """
        if not task_id or not agent_id:
            return "错误: task_id 和 agent_id 均为必填参数"

        res = self._store.complete_task(task_id, agent_id, result)
        status = res["status"]
        msg = STATUS_MESSAGES.get(status, f"未知结果: {status}")

        if status == "ok":
            unblocked = res.get("unblocked", [])
            lines = [f"[{task_id}] {msg}"]
            if unblocked:
                lines.append(f"已解锁下游任务: {', '.join(unblocked)}")
            else:
                lines.append("无下游任务被解锁")
            logger.info(f"[CompleteTaskTool] {agent_id} complete {task_id}: ok")
            return "\n".join(lines)

        logger.info(f"[CompleteTaskTool] {agent_id} complete {task_id}: {status}")
        return f"[{task_id}] {msg}"
