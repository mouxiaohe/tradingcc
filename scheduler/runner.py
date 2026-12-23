"""统一入口：SchedulerRunner 管理 CronScheduler + Coordinator。"""

from __future__ import annotations

import logging
from queue import Queue
from typing import Any, Callable, Optional

from tradingcc.agent_loop.loop import AgentLoopConfig, AgentLoopResult
from tradingcc.agent_loop.tool import ToolRegistry
from tradingcc.scheduler.coordinator import Coordinator, QueueMessage
from tradingcc.scheduler.cron import CronJob, CronScheduler

logger = logging.getLogger(__name__)


class SchedulerRunner:
    """统一管理 CronScheduler + Coordinator。

    提供：
    - 注册/注销定时任务
    - 外部投递消息
    - 统一启停
    """

    def __init__(
        self,
        llm: Any,
        tool_registry: ToolRegistry,
        config: Optional[AgentLoopConfig] = None,
        result_callback: Optional[Callable[[QueueMessage, AgentLoopResult], None]] = None,
    ) -> None:
        self._queue: Queue = Queue()
        self._scheduler = CronScheduler(self._queue)
        self._coordinator = Coordinator(
            queue=self._queue,
            llm=llm,
            tool_registry=tool_registry,
            config=config,
            result_callback=result_callback,
        )

    @property
    def queue(self) -> Queue:
        """暴露队列，供外部直接投递消息。"""
        return self._queue

    @property
    def scheduler(self) -> CronScheduler:
        """暴露调度器。"""
        return self._scheduler

    @property
    def coordinator(self) -> Coordinator:
        """暴露协调器。"""
        return self._coordinator

    def register(self, job: CronJob) -> None:
        """注册定时任务。"""
        self._scheduler.register(job)

    def unregister(self, job_id: str) -> bool:
        """注销定时任务。"""
        return self._scheduler.unregister(job_id)

    def submit(self, content: str, source: str = "user", **metadata: Any) -> None:
        """外部投递消息到队列。

        Args:
            content: 消息内容（prompt）。
            source: 消息来源。
            **metadata: 额外元数据。
        """
        msg = QueueMessage(
            source=source,
            content=content,
            metadata=metadata,
        )
        self._queue.put(msg)

    def start(self) -> None:
        """同时启动协调器和调度器。"""
        logger.info("[SchedulerRunner] 启动...")
        self._coordinator.start()
        self._scheduler.start()
        logger.info("[SchedulerRunner] 已启动")

    def stop(self) -> None:
        """同时停止调度器和协调器。"""
        logger.info("[SchedulerRunner] 停止...")
        self._scheduler.stop()
        self._coordinator.stop()
        logger.info("[SchedulerRunner] 已停止")
