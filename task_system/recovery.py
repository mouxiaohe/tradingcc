"""任务恢复模块。

系统重启后扫描 .tasks/ 目录，找出未完成的任务，
并将中断的 in_progress 任务重置为 pending 以便重新认领。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import List

import portalocker

from tradingcc.task_system.task import Task, TaskStore

logger = logging.getLogger(__name__)


def load_pending_tasks(store: TaskStore) -> List[Task]:
    """加载所有未完成的任务（pending + in_progress）。

    Args:
        store: TaskStore 实例。

    Returns:
        按 created_at 升序排列的未完成任务列表。
    """
    all_tasks = store.list()
    pending = [t for t in all_tasks if t.status in ("pending", "in_progress")]
    pending.sort(key=lambda t: t.created_at)
    logger.info(
        f"[recovery] 加载 {len(pending)} 个未完成任务 "
        f"(pending={sum(1 for t in pending if t.status == 'pending')}, "
        f"in_progress={sum(1 for t in pending if t.status == 'in_progress')})"
    )
    return pending


def reset_interrupted_tasks(store: TaskStore) -> List[str]:
    """重置中断的 in_progress 任务为 pending。

    系统崩溃时正在执行的任务（in_progress）在重启后需要重新认领。
    对每个中断任务获取文件锁后重置 status/owner/result。

    Args:
        store: TaskStore 实例。

    Returns:
        被重置的任务 ID 列表。
    """
    all_tasks = store.list()
    interrupted = [t for t in all_tasks if t.status == "in_progress"]

    if not interrupted:
        logger.info("[recovery] 无中断任务需要重置")
        return []

    reset_ids: List[str] = []
    for task in interrupted:
        path = store.task_path(task.id)
        try:
            with open(path, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                try:
                    data = json.load(f)
                    current = Task.from_dict(data)

                    if current.status != "in_progress":
                        continue

                    current.status = "pending"
                    current.owner = ""
                    current.result = ""
                    current.updated_at = datetime.now().isoformat()

                    f.seek(0)
                    f.truncate()
                    json.dump(
                        current.to_dict(), f, ensure_ascii=False, indent=2
                    )
                finally:
                    portalocker.unlock(f)

            reset_ids.append(task.id)
            logger.info(f"[recovery] 重置中断任务 {task.id} (原 owner: {task.owner})")

        except portalocker.exceptions.AlreadyLocked:
            logger.warning(f"[recovery] 任务 {task.id} 被锁定，跳过重置")
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[recovery] 重置任务 {task.id} 失败: {e}")

    logger.info(f"[recovery] 共重置 {len(reset_ids)} 个中断任务")
    return reset_ids
