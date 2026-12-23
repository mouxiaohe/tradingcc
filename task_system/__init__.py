"""task_system 包：持久化任务存储系统。

提供 Task 数据类和 TaskStore 持久化存储，
每个任务以独立 JSON 文件存放在 .tasks/{id}.json。
"""

from tradingcc.task_system.claim_tool import ClaimTaskTool
from tradingcc.task_system.complete_tool import CompleteTaskTool
from tradingcc.task_system.create_tool import CreateTaskTool
from tradingcc.task_system.list_tool import ListTasksTool
from tradingcc.task_system.recovery import load_pending_tasks, reset_interrupted_tasks
from tradingcc.task_system.task import Task, TaskStore
from tradingcc.task_system.worktree import Worktree, WorktreeManager

__all__ = [
    "Task",
    "TaskStore",
    "ClaimTaskTool",
    "CompleteTaskTool",
    "CreateTaskTool",
    "ListTasksTool",
    "load_pending_tasks",
    "reset_interrupted_tasks",
    "Worktree",
    "WorktreeManager",
]
