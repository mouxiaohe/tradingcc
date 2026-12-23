"""后台任务管理器：使用线程池异步执行任务，不阻塞主循环。"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class BackgroundTask:
    """后台任务。

    Attributes:
        id: 任务唯一标识。
        name: 任务名称（描述性）。
        func: 要执行的函数。
        args: 函数位置参数。
        kwargs: 函数字典参数。
        status: 任务状态（pending / running / completed / failed）。
        result: 任务执行结果。
        error: 错误信息（仅 failed 状态）。
        created_at: 创建时间。
        completed_at: 完成时间。
    """

    id: str
    name: str
    func: Callable
    args: Tuple = ()
    kwargs: Dict = field(default_factory=dict)
    status: str = "pending"
    result: Any = None
    error: Optional[str] = None
    created_at: str = ""
    completed_at: str = ""


class FunctionRegistry:
    """可后台执行的函数注册表。

    模型不能直接传递任意函数，需要通过名称查找预注册的函数。
    """

    def __init__(self) -> None:
        self._functions: Dict[str, Callable] = {}

    def register(self, name: str, func: Callable) -> None:
        """注册函数。"""
        self._functions[name] = func
        logger.debug(f"[FunctionRegistry] 注册函数: {name}")

    def get(self, name: str) -> Optional[Callable]:
        """获取函数。"""
        return self._functions.get(name)

    def list(self) -> List[str]:
        """列出所有已注册函数名。"""
        return list(self._functions.keys())


class BackgroundTaskManager:
    """后台任务管理器。

    使用 ThreadPoolExecutor 管理线程池，
    支持提交、查询、取消后台任务。
    任务完成后结果自动写入 TradingContext.background_results。
    """

    def __init__(
        self,
        max_workers: int = 4,
        context: Optional[Any] = None,
    ) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._tasks: Dict[str, BackgroundTask] = {}
        self._futures: Dict[str, Future] = {}
        self._context = context
        self._function_registry = FunctionRegistry()

    @property
    def function_registry(self) -> FunctionRegistry:
        """函数注册表。"""
        return self._function_registry

    def submit(
        self,
        name: str,
        func: Callable,
        *args,
        task_id: Optional[str] = None,
        **kwargs,
    ) -> str:
        """提交后台任务。

        Args:
            name: 任务名称。
            func: 要执行的函数。
            *args: 函数位置参数。
            task_id: 自定义任务 ID（可选，默认自动生成）。
            **kwargs: 函数字典参数。

        Returns:
            task_id
        """
        if task_id is None:
            task_id = str(uuid.uuid4())

        task = BackgroundTask(
            id=task_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs,
            created_at=datetime.now().isoformat(),
        )

        self._tasks[task_id] = task

        future = self._executor.submit(self._execute_task, task)
        self._futures[task_id] = future

        future.add_done_callback(lambda f: self._on_task_done(task_id, f))

        logger.info(f"[BackgroundTaskManager] 提交任务: {task_id} ({name})")
        return task_id

    def submit_by_name(
        self,
        task_name: str,
        function_name: str,
        args: Optional[List] = None,
        task_id: Optional[str] = None,
    ) -> str:
        """通过函数名提交任务（从注册表查找）。

        Args:
            task_name: 任务名称。
            function_name: 已注册函数名。
            args: 函数参数列表。
            task_id: 自定义任务 ID。

        Returns:
            task_id

        Raises:
            ValueError: 函数未注册。
        """
        func = self._function_registry.get(function_name)
        if func is None:
            raise ValueError(f"函数未注册: {function_name}")

        return self.submit(
            task_name,
            func,
            *(args or []),
            task_id=task_id,
        )

    def cancel(self, task_id: str) -> bool:
        """尝试取消任务（仅 pending 状态可取消）。

        Returns:
            True 表示成功取消，False 表示无法取消。
        """
        task = self._tasks.get(task_id)
        if task is None:
            return False

        if task.status != "pending":
            return False

        future = self._futures.get(task_id)
        if future and future.cancel():
            task.status = "failed"
            task.error = "已取消"
            task.completed_at = datetime.now().isoformat()
            logger.info(f"[BackgroundTaskManager] 取消任务: {task_id}")
            return True

        return False

    def get_task(self, task_id: str) -> Optional[BackgroundTask]:
        """获取任务状态和结果。"""
        return self._tasks.get(task_id)

    def list_tasks(self, status_filter: Optional[str] = None) -> List[BackgroundTask]:
        """列出任务，可选按状态过滤。"""
        tasks = list(self._tasks.values())
        if status_filter:
            tasks = [t for t in tasks if t.status == status_filter]
        return tasks

    def wait(self, task_id: str, timeout: Optional[float] = None) -> Any:
        """等待任务完成并返回结果。

        Args:
            task_id: 任务 ID。
            timeout: 超时秒数（None 表示无限等待）。

        Returns:
            任务结果。

        Raises:
            KeyError: 任务不存在。
            TimeoutError: 等待超时。
            RuntimeError: 任务失败。
        """
        future = self._futures.get(task_id)
        if future is None:
            raise KeyError(f"任务不存在: {task_id}")

        try:
            future.result(timeout=timeout)
        except TimeoutError:
            raise

        task = self._tasks[task_id]
        if task.status == "failed":
            raise RuntimeError(f"任务失败: {task.error}")

        return task.result

    def shutdown(self, wait: bool = True) -> None:
        """关闭线程池。"""
        self._executor.shutdown(wait=wait)
        logger.info("[BackgroundTaskManager] 线程池已关闭")

    def _execute_task(self, task: BackgroundTask) -> None:
        """执行任务并更新状态。"""
        task.status = "running"
        logger.debug(f"[BackgroundTaskManager] 执行任务: {task.id} ({task.name})")

        try:
            result = task.func(*task.args, **task.kwargs)
            task.result = result
            task.status = "completed"
            task.completed_at = datetime.now().isoformat()
            logger.info(f"[BackgroundTaskManager] 任务完成: {task.id}")
        except Exception as e:
            task.status = "failed"
            task.error = str(e)
            task.completed_at = datetime.now().isoformat()
            logger.error(f"[BackgroundTaskManager] 任务失败: {task.id} - {e}")

    def _on_task_done(self, task_id: str, future: Future) -> None:
        """任务完成回调：将结果写入 context。"""
        task = self._tasks.get(task_id)
        if task is None:
            return

        if self._context is not None and hasattr(self._context, "background_results"):
            self._context.background_results[task_id] = {
                "name": task.name,
                "status": task.status,
                "result": task.result,
                "error": task.error,
                "completed_at": task.completed_at,
            }
