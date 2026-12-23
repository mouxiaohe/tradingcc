"""Task 数据结构 + TaskStore 持久化存储。

每个任务以独立 JSON 文件存放在 .tasks/{id}.json，
支持创建、读取、列表、更新操作。
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import portalocker

logger = logging.getLogger(__name__)

VALID_STATUSES = ("pending", "in_progress", "completed", "cancelled")


@dataclass
class Task:
    """单个任务。"""

    id: str
    subject: str
    description: str = ""
    status: str = "pending"
    owner: str = ""
    blocked_by: List[str] = field(default_factory=list)
    result: str = ""
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "subject": self.subject,
            "description": self.description,
            "status": self.status,
            "owner": self.owner,
            "blocked_by": list(self.blocked_by),
            "result": self.result,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> Task:
        return cls(
            id=str(data["id"]),
            subject=str(data.get("subject", "")),
            description=str(data.get("description", "")),
            status=str(data.get("status", "pending")),
            owner=str(data.get("owner", "")),
            blocked_by=list(data.get("blocked_by") or []),
            result=str(data.get("result", "")),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    def is_blocked(self, store: TaskStore) -> bool:
        """检查 blocked_by 中的任务是否全部 completed。

        Args:
            store: TaskStore 实例，用于查询依赖任务状态。

        Returns:
            True 表示仍有前置任务未完成，False 表示可以执行。
        """
        for dep_id in self.blocked_by:
            dep = store.get(dep_id)
            if dep is None or dep.status != "completed":
                return True
        return False

    def can_start(self, store: TaskStore) -> bool:
        """检查任务是否可以开始执行（pending 且无阻塞依赖）。"""
        return self.status == "pending" and not self.is_blocked(store)


class TaskStore:
    """任务持久化存储。

    每个任务以 .tasks/{id}.json 独立文件存储，
    支持 create / get / list / update 操作。
    """

    def __init__(self, base_dir: str = ".") -> None:
        self._tasks_dir = Path(base_dir) / ".tasks"
        self._tasks_dir.mkdir(parents=True, exist_ok=True)

    def _task_path(self, task_id: str) -> Path:
        return self._tasks_dir / f"{task_id}.json"

    def create(self, task: Task) -> Task:
        """创建任务并持久化到 JSON 文件。

        Args:
            task: Task 实例（id 不可与已有任务重复）。

        Returns:
            设置了 created_at / updated_at 的 Task。

        Raises:
            ValueError: id 为空或已存在。
        """
        if not task.id:
            raise ValueError("任务 id 不能为空")

        path = self._task_path(task.id)
        if path.exists():
            raise ValueError(f"任务 id 已存在: {task.id}")

        now = datetime.now().isoformat()
        task.created_at = now
        task.updated_at = now

        self._write(task)
        logger.info(f"[TaskStore] 创建任务 {task.id}: {task.subject}")
        return task

    def get(self, task_id: str) -> Optional[Task]:
        """按 id 读取任务。

        Args:
            task_id: 任务 ID。

        Returns:
            Task 实例，不存在返回 None。
        """
        path = self._task_path(task_id)
        if not path.exists():
            return None

        data = self._read_json(path)
        if data is None:
            return None
        return Task.from_dict(data)

    def list(self, status_filter: Optional[str] = None) -> List[Task]:
        """列出所有任务，可选按 status 过滤。

        Args:
            status_filter: 状态过滤（如 "pending"），None 表示不过滤。

        Returns:
            Task 列表。
        """
        tasks: List[Task] = []
        for path in sorted(self._tasks_dir.glob("*.json")):
            data = self._read_json(path)
            if data is None:
                continue
            task = Task.from_dict(data)
            if status_filter is None or task.status == status_filter:
                tasks.append(task)
        return tasks

    def update(self, task: Task) -> bool:
        """更新任务并写回 JSON。

        Args:
            task: Task 实例（必须已存在）。

        Returns:
            True 表示更新成功，False 表示任务不存在。
        """
        path = self._task_path(task.id)
        if not path.exists():
            return False

        task.updated_at = datetime.now().isoformat()
        self._write(task)
        logger.info(f"[TaskStore] 更新任务 {task.id}: status={task.status}")
        return True

    def task_path(self, task_id: str) -> Path:
        """返回任务 JSON 文件路径。"""
        return self._task_path(task_id)

    def claim_task(self, task_id: str, agent_id: str) -> str:
        """原子认领任务（带文件独占锁）。

        流程：获取独占锁 → 读取 → 校验 status/blocked_by → 写入 → 释放锁。

        Args:
            task_id: 任务 ID。
            agent_id: 认领者标识。

        Returns:
            "ok" 成功, "not_found" 任务不存在, "not_pending" 状态非 pending,
            "blocked" 前置依赖未完成, "locked" 文件被其他进程锁定。
        """
        path = self._task_path(task_id)
        if not path.exists():
            return "not_found"

        try:
            with open(path, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                try:
                    data = json.load(f)
                    task = Task.from_dict(data)

                    if task.status != "pending":
                        return "not_pending"

                    for dep_id in task.blocked_by:
                        dep = self.get(dep_id)
                        if dep is None or dep.status != "completed":
                            return "blocked"

                    task.status = "in_progress"
                    task.owner = agent_id
                    task.updated_at = datetime.now().isoformat()

                    f.seek(0)
                    f.truncate()
                    json.dump(task.to_dict(), f, ensure_ascii=False, indent=2)
                finally:
                    portalocker.unlock(f)

        except portalocker.exceptions.AlreadyLocked:
            return "locked"
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[TaskStore] claim_task 异常 {task_id}: {e}")
            return "not_found"

        logger.info(f"[TaskStore] {agent_id} 认领任务 {task_id}")
        return "ok"

    def complete_task(
        self, task_id: str, agent_id: str, result: str
    ) -> Dict[str, object]:
        """原子完成任务并扫描依赖解锁（带文件独占锁）。

        流程：获取锁 → 校验 owner/status → 写入 completed →
        释放锁 → 扫描下游任务 → 返回解锁列表。

        Args:
            task_id: 任务 ID。
            agent_id: 完成者标识（必须与 owner 一致）。
            result: 任务结果文本。

        Returns:
            成功: {"status": "ok", "unblocked": [task_id, ...]}
            失败: {"status": "not_found"|"not_in_progress"|"wrong_owner"|"locked"}
        """
        path = self._task_path(task_id)
        if not path.exists():
            return {"status": "not_found"}

        try:
            with open(path, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                try:
                    data = json.load(f)
                    task = Task.from_dict(data)

                    if task.status != "in_progress":
                        return {"status": "not_in_progress"}

                    if task.owner != agent_id:
                        return {"status": "wrong_owner"}

                    task.status = "completed"
                    task.result = result
                    task.updated_at = datetime.now().isoformat()

                    f.seek(0)
                    f.truncate()
                    json.dump(task.to_dict(), f, ensure_ascii=False, indent=2)
                finally:
                    portalocker.unlock(f)

        except portalocker.exceptions.AlreadyLocked:
            return {"status": "locked"}
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[TaskStore] complete_task 异常 {task_id}: {e}")
            return {"status": "not_found"}

        unblocked = self._scan_unblocked(task_id)
        logger.info(
            f"[TaskStore] {agent_id} 完成任务 {task_id}, "
            f"解锁 {len(unblocked)} 个下游任务"
        )
        return {"status": "ok", "unblocked": unblocked}

    def _scan_unblocked(self, completed_task_id: str) -> List[str]:
        """扫描所有任务，找出因 completed_task_id 完成而解除阻塞的任务。"""
        unblocked: List[str] = []
        for path in sorted(self._tasks_dir.glob("*.json")):
            data = self._read_json(path)
            if data is None:
                continue
            task = Task.from_dict(data)
            if completed_task_id in task.blocked_by and task.can_start(self):
                unblocked.append(task.id)
        return unblocked

    def _write(self, task: Task) -> None:
        path = self._task_path(task.id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(task.to_dict(), f, ensure_ascii=False, indent=2)

    def _read_json(self, path: Path) -> Optional[Dict]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"[TaskStore] 读取失败 {path}: {e}")
            return None
