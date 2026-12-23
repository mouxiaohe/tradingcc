"""scheduler 包：定时任务调度与执行系统。

基于消息队列的统一调度架构：
- CronScheduler: 后台线程轮询 cron 表达式，触发时入队
- Coordinator: 从队列消费消息，调用 agent_loop 执行
- SchedulerRunner: 统一管理调度器和协调器
- BackgroundTaskManager: 后台任务管理器（非阻塞 I/O）

核心原则：所有输入统一转化为队列消息，agent_loop 不做改动。
"""

from tradingcc.scheduler.background import (
    BackgroundTask,
    BackgroundTaskManager,
    FunctionRegistry,
)
from tradingcc.scheduler.cron import CronJob, CronScheduler
from tradingcc.scheduler.coordinator import Coordinator, QueueMessage
from tradingcc.scheduler.runner import SchedulerRunner

__all__ = [
    "BackgroundTask",
    "BackgroundTaskManager",
    "Coordinator",
    "CronJob",
    "CronScheduler",
    "FunctionRegistry",
    "QueueMessage",
    "SchedulerRunner",
]
