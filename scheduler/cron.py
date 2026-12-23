"""Cron 调度器：后台线程轮询 cron 表达式，触发时将消息放入队列。

支持 durable 任务持久化到磁盘，跨重启恢复。
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict, dataclass
from queue import Queue
from threading import Event, Thread
from typing import Any, Dict, List, Optional

import portalocker
from croniter import croniter

logger = logging.getLogger(__name__)

DEBOUNCE_SECONDS = 60
DEFAULT_PERSIST_PATH = ".scheduled_tasks.json"


@dataclass
class CronJob:
    """定时任务定义。

    Attributes:
        id: 任务唯一标识。
        cron: cron 表达式，如 "*/5 * * * *"。
        prompt: 触发时入队的提示词。
        recurring: 是否重复执行（False 则触发一次后自动注销）。
        durable: 是否持久化（跨重启恢复）。
    """

    id: str
    cron: str
    prompt: str
    recurring: bool = True
    durable: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> CronJob:
        return cls(
            id=str(data["id"]),
            cron=str(data["cron"]),
            prompt=str(data["prompt"]),
            recurring=bool(data.get("recurring", True)),
            durable=bool(data.get("durable", False)),
        )


class CronScheduler:
    """Cron 调度器。

    后台线程每秒轮询所有注册的 CronJob，
    使用 croniter 判断是否匹配当前时间，
    匹配时将任务消息放入队列。

    去重机制：每个任务触发后 60 秒内不重复触发。
    持久化：durable=True 的任务写入磁盘，重启后自动恢复。
    """

    def __init__(
        self,
        queue: Queue,
        persist_path: str = DEFAULT_PERSIST_PATH,
    ) -> None:
        self._queue = queue
        self._persist_path = persist_path
        self._jobs: Dict[str, CronJob] = {}
        self._iterators: Dict[str, croniter] = {}
        self._last_fired: Dict[str, float] = {}
        self._running = False
        self._stop_event = Event()
        self._thread: Optional[Thread] = None

    def register(self, job: CronJob) -> None:
        """注册 CronJob。

        Args:
            job: CronJob 实例。

        Raises:
            ValueError: cron 表达式无效或 id 已存在。
        """
        if job.id in self._jobs:
            raise ValueError(f"CronJob id 已存在: {job.id}")

        if not croniter.is_valid(job.cron):
            raise ValueError(f"无效的 cron表达式: {job.cron}")

        self._jobs[job.id] = job
        self._iterators[job.id] = croniter(job.cron)
        self._last_fired[job.id] = 0.0

        if job.durable:
            self._save_to_disk()

        logger.info(f"[CronScheduler] 注册任务: {job.id}, cron={job.cron}, durable={job.durable}")

    def unregister(self, job_id: str) -> bool:
        """注销 CronJob。

        Args:
            job_id: 任务 ID。

        Returns:
            True 表示成功注销，False 表示任务不存在。
        """
        if job_id not in self._jobs:
            return False

        job = self._jobs[job_id]
        was_durable = job.durable

        del self._jobs[job_id]
        del self._iterators[job_id]
        self._last_fired.pop(job_id, None)

        if was_durable:
            self._remove_from_disk(job_id)

        logger.info(f"[CronScheduler] 注销任务: {job_id}")
        return True

    def start(self) -> None:
        """启动后台调度线程。

        启动前先从磁盘恢复 durable 任务。
        """
        if self._running:
            return

        self._load_from_disk()

        self._running = True
        self._stop_event.clear()
        self._thread = Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

        logger.info("[CronScheduler] 调度器已启动")

    def stop(self) -> None:
        """停止调度。"""
        if not self._running:
            return

        self._running = False
        self._stop_event.set()

        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

        logger.info("[CronScheduler] 调度器已停止")

    def _poll_loop(self) -> None:
        """每秒轮询，检查所有 job 是否匹配当前时间。"""
        while self._running and not self._stop_event.is_set():
            now = time.time()

            for job_id, job in list(self._jobs.items()):
                if self._should_fire(job_id, job, now):
                    self._fire(job, now)

            self._stop_event.wait(timeout=1.0)

    def _should_fire(self, job_id: str, job: CronJob, now: float) -> bool:
        """判断 job 是否应该触发。

        条件：
        1. croniter 的下次触发时间 <= 当前时间
        2. 距上次触发 >= 60 秒（去重）
        """
        last_fired = self._last_fired.get(job_id, 0.0)

        if now - last_fired < DEBOUNCE_SECONDS:
            return False

        iterator = self._iterators[job_id]
        next_fire = iterator.get_next(float)

        if next_fire <= now:
            return True

        return False

    def _fire(self, job: CronJob, now: float) -> None:
        """触发任务：将消息放入队列。"""
        self._last_fired[job.id] = now

        message = {
            "source": "cron",
            "job_id": job.id,
            "content": job.prompt,
            "fired_at": now,
        }

        self._queue.put(message)

        logger.info(f"[CronScheduler] 触发任务: {job.id}")

        if not job.recurring:
            self.unregister(job.id)
            logger.info(f"[CronScheduler] 非重复任务，已注销: {job.id}")

    def _save_to_disk(self) -> None:
        """将 durable=True 的任务写入 JSON 文件（带文件锁）。"""
        durable_jobs = [job.to_dict() for job in self._jobs.values() if job.durable]

        try:
            with open(self._persist_path, "w", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX)
                try:
                    json.dump(durable_jobs, f, ensure_ascii=False, indent=2)
                finally:
                    portalocker.unlock(f)

            logger.debug(f"[CronScheduler] 持久化 {len(durable_jobs)} 个任务到 {self._persist_path}")
        except OSError as e:
            logger.warning(f"[CronScheduler] 持久化失败: {e}")

    def _load_from_disk(self) -> None:
        """从 JSON 文件加载 durable 任务并注册（带文件锁）。"""
        if not os.path.exists(self._persist_path):
            return

        try:
            with open(self._persist_path, "r", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_SH)
                try:
                    data = json.load(f)
                finally:
                    portalocker.unlock(f)

            if not isinstance(data, list):
                logger.warning(f"[CronScheduler] 持久化文件格式错误: 期望 list")
                return

            loaded_count = 0
            for item in data:
                try:
                    job = CronJob.from_dict(item)
                    if job.id not in self._jobs:
                        self._jobs[job.id] = job
                        self._iterators[job.id] = croniter(job.cron)
                        self._last_fired[job.id] = 0.0
                        loaded_count += 1
                except (KeyError, ValueError) as e:
                    logger.warning(f"[CronScheduler] 跳过无效任务: {e}")

            logger.info(f"[CronScheduler] 从 {self._persist_path} 恢复 {loaded_count} 个持久化任务")
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[CronScheduler] 加载持久化文件失败: {e}")

    def _remove_from_disk(self, job_id: str) -> None:
        """从磁盘删除指定任务（recurring=False 执行后调用）。"""
        if not os.path.exists(self._persist_path):
            return

        try:
            with open(self._persist_path, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX)
                try:
                    data = json.load(f)
                    data = [item for item in data if item.get("id") != job_id]
                    f.seek(0)
                    f.truncate()
                    json.dump(data, f, ensure_ascii=False, indent=2)
                finally:
                    portalocker.unlock(f)

            logger.debug(f"[CronScheduler] 从磁盘删除任务: {job_id}")
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[CronScheduler] 从磁盘删除任务失败: {e}")

    @property
    def job_count(self) -> int:
        """当前注册的任务数量。"""
        return len(self._jobs)

    def get_job(self, job_id: str) -> Optional[CronJob]:
        """获取指定任务。"""
        return self._jobs.get(job_id)

    def list_jobs(self) -> List[CronJob]:
        """列出所有任务。"""
        return list(self._jobs.values())
