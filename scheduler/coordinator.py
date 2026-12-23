"""协调器：从队列消费消息，调用 agent_loop 执行。

核心原则：agent_loop 本身不做任何改动。
"""

from __future__ import annotations

import logging
import queue
from dataclasses import dataclass, field
from queue import Queue
from threading import Event, Thread
from typing import Any, Callable, Dict, List, Optional

from langchain_core.messages import HumanMessage

from tradingcc.agent_loop.loop import AgentLoopConfig, AgentLoopResult, agent_loop
from tradingcc.agent_loop.tool import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class QueueMessage:
    """统一消息格式。

    Attributes:
        source: 消息来源，如 "cron" / "user" / "external"。
        content: 消息内容（prompt）。
        job_id: cron 任务 ID（仅 cron 来源时有值）。
        metadata: 扩展数据。
    """

    source: str
    content: str
    job_id: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> QueueMessage:
        """从字典创建（兼容 CronScheduler 的 dict 格式）。"""
        return cls(
            source=data.get("source", "unknown"),
            content=data.get("content", ""),
            job_id=data.get("job_id", ""),
            metadata={
                k: v
                for k, v in data.items()
                if k not in ("source", "content", "job_id")
            },
        )


class Coordinator:
    """协调器：从队列消费消息，调用 agent_loop 执行。

    后台线程持续从队列读取消息，
    将消息内容作为 HumanMessage 传给 agent_loop。
    """

    def __init__(
        self,
        queue: Queue,
        llm: Any,
        tool_registry: ToolRegistry,
        config: Optional[AgentLoopConfig] = None,
        result_callback: Optional[Callable[[QueueMessage, AgentLoopResult], None]] = None,
    ) -> None:
        self._queue = queue
        self._llm = llm
        self._tool_registry = tool_registry
        self._config = config or AgentLoopConfig()
        self._result_callback = result_callback
        self._running = False
        self._stop_event = Event()
        self._thread: Optional[Thread] = None
        self._processed_count = 0

    def start(self) -> None:
        """启动协调线程。"""
        if self._running:
            return

        self._running = True
        self._stop_event.clear()
        self._thread = Thread(target=self._consume_loop, daemon=True)
        self._thread.start()

        logger.info("[Coordinator] 协调器已启动")

    def stop(self) -> None:
        """停止协调。"""
        if not self._running:
            return

        self._running = False
        self._stop_event.set()

        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

        logger.info("[Coordinator] 协调器已停止")

    def _consume_loop(self) -> None:
        """持续从队列读取消息并处理。"""
        while self._running and not self._stop_event.is_set():
            try:
                raw = self._queue.get(timeout=1.0)
                msg = self._normalize(raw)
                self._handle_message(msg)
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"[Coordinator] 处理消息异常: {e}")

    def _normalize(self, raw: Any) -> QueueMessage:
        """将队列中的原始数据标准化为 QueueMessage。"""
        if isinstance(raw, QueueMessage):
            return raw
        elif isinstance(raw, dict):
            return QueueMessage.from_dict(raw)
        else:
            return QueueMessage(source="unknown", content=str(raw))

    def _handle_message(self, msg: QueueMessage) -> None:
        """处理单条消息：调用 agent_loop。"""
        self._processed_count += 1

        logger.info(
            f"[Coordinator] 处理消息 #{self._processed_count}: "
            f"source={msg.source}, job_id={msg.job_id}"
        )

        result = agent_loop(
            llm=self._llm,
            messages=[HumanMessage(content=msg.content)],
            tool_registry=self._tool_registry,
            config=self._config,
        )

        logger.info(
            f"[Coordinator] 完成: source={msg.source}, "
            f"迭代 {result.iterations}, "
            f"工具调用 {result.tool_calls_count}, "
            f"耗时 {result.elapsed_seconds:.1f}s"
        )

        if self._result_callback:
            try:
                self._result_callback(msg, result)
            except Exception as e:
                logger.error(f"[Coordinator] 结果回调异常: {e}")

    @property
    def processed_count(self) -> int:
        """已处理的消息数量。"""
        return self._processed_count
