"""消息总线（文件收件箱）。

基于 .teams/ 目录的 JSONL 文件实现 Agent 间异步通信。
每个 Agent 拥有独立的收件箱文件，支持发送、接收、广播和轮询。

目录结构：
    .teams/<session_id>/
        <agent_name>.jsonl    # 每个 Agent 的收件箱
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from tradingcc.teams.message import Message

logger = logging.getLogger(__name__)

DEFAULT_TEAMS_DIR = ".teams"


class MessageBus:
    """基于文件系统的消息总线。

    每个 session 对应 .teams/<session_id>/ 目录，
    每个 Agent 在该目录下有一个 <agent_name>.jsonl 收件箱文件。

    核心方法：
        send / broadcast: 写入消息到目标收件箱
        receive: 队列消费模式，返回所有新消息并标记已读
        query: 按条件查询历史消息（不影响消费状态）
        peek: 查看未读数量
    """

    def __init__(
        self,
        session_id: str,
        teams_dir: str = DEFAULT_TEAMS_DIR,
    ) -> None:
        self.session_id = session_id
        self._base_dir = Path(teams_dir) / session_id
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._read_offsets: Dict[str, int] = {}
        logger.info(f"[MessageBus] 初始化 session={session_id}, 目录={self._base_dir}")

    @property
    def session_dir(self) -> Path:
        return self._base_dir

    def _inbox_path(self, agent_name: str) -> Path:
        return self._base_dir / f"{agent_name}.jsonl"

    def register_agent(self, agent_name: str) -> None:
        """注册 Agent（创建空收件箱）。

        如果文件已存在则跳过，不覆盖历史消息。
        """
        path = self._inbox_path(agent_name)
        if not path.exists():
            path.touch()
            logger.info(f"[MessageBus] 注册 Agent: {agent_name}")

    def send(self, message: Message) -> None:
        """发送消息到指定 Agent 的收件箱。

        Args:
            message: 要发送的消息。recipient 字段决定目标收件箱。
        """
        if message.recipient == "all":
            self.broadcast(message)
            return

        path = self._inbox_path(message.recipient)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(message.to_json() + "\n")
        logger.debug(f"[MessageBus] {message.sender} -> {message.recipient}: {message.msg_type}")

    def broadcast(self, message: Message, exclude: Optional[List[str]] = None) -> None:
        """广播消息到所有已注册 Agent 的收件箱。

        Args:
            message: 要广播的消息。
            exclude: 排除的 Agent 列表。
        """
        exclude_set = set(exclude or [])
        exclude_set.add(message.sender)

        for jsonl_file in self._base_dir.glob("*.jsonl"):
            agent_name = jsonl_file.stem
            if agent_name in exclude_set:
                continue
            with open(jsonl_file, "a", encoding="utf-8") as f:
                f.write(message.to_json() + "\n")

        logger.debug(
            f"[MessageBus] 广播 from {message.sender}: {message.msg_type} "
            f"(排除 {exclude_set})"
        )

    def receive(self, agent_name: str) -> List[Message]:
        """读取并消费 Agent 收件箱中的所有新消息。

        纯队列模式：返回自上次 receive 以来新增的全部消息，
        并推进读取游标。不支持过滤——如需按条件查询请使用 query()。

        Args:
            agent_name: 接收者名称。

        Returns:
            新消息列表（按写入顺序）。
        """
        path = self._inbox_path(agent_name)
        if not path.exists():
            return []

        offset = self._read_offsets.get(agent_name, 0)

        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        messages: List[Message] = []
        for line in lines[offset:]:
            line = line.strip()
            if not line:
                continue
            try:
                messages.append(Message.from_json(line))
            except (json.JSONDecodeError, TypeError) as e:
                logger.warning(f"[MessageBus] 跳过损坏消息: {e}")

        self._read_offsets[agent_name] = len(lines)
        return messages

    def query(
        self,
        agent_name: str,
        msg_type: Optional[str] = None,
        thread_id: Optional[str] = None,
    ) -> List[Message]:
        """按条件查询 Agent 收件箱中的全部消息（不影响消费状态）。

        始终从头读取整个文件，按条件过滤后返回。
        不修改读取游标，可重复调用。

        Args:
            agent_name: 接收者名称。
            msg_type: 按消息类型过滤（None 表示不过滤）。
            thread_id: 按线程过滤（None 表示不过滤）。

        Returns:
            匹配的消息列表。
        """
        path = self._inbox_path(agent_name)
        if not path.exists():
            return []

        messages: List[Message] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = Message.from_json(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                if msg_type and msg.msg_type != msg_type:
                    continue
                if thread_id and msg.thread_id != thread_id:
                    continue
                messages.append(msg)

        return messages

    def receive_all(
        self,
        agent_name: str,
        msg_type: Optional[str] = None,
        thread_id: Optional[str] = None,
    ) -> List[Message]:
        """读取收件箱中所有消息（不推进游标，支持过滤）。

        等价于 query()，保留此方法名以兼容旧调用。

        Args:
            agent_name: 接收者名称。
            msg_type: 按消息类型过滤。
            thread_id: 按线程过滤。

        Returns:
            全部消息列表。
        """
        return self.query(agent_name, msg_type=msg_type, thread_id=thread_id)

    def peek(self, agent_name: str) -> int:
        """查看 Agent 收件箱中未读消息数量（不推进游标）。

        Args:
            agent_name: Agent 名称。

        Returns:
            未读消息数量。
        """
        path = self._inbox_path(agent_name)
        if not path.exists():
            return 0

        offset = self._read_offsets.get(agent_name, 0)
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        return sum(1 for line in lines[offset:] if line.strip())

    def get_history(
        self,
        thread_id: str,
        agent_name: Optional[str] = None,
    ) -> List[Message]:
        """获取指定线程的完整消息历史。

        从所有 Agent 的收件箱中收集属于同一 thread 的消息，
        按时间戳排序返回。

        Args:
            thread_id: 线程标识。
            agent_name: 仅查看某个 Agent 收到的消息（None 表示全局）。

        Returns:
            按时间排序的消息列表。
        """
        all_messages: List[Message] = []
        seen_ids: set = set()

        files = (
            [self._inbox_path(agent_name)]
            if agent_name
            else self._base_dir.glob("*.jsonl")
        )

        for jsonl_file in files:
            if not jsonl_file.exists():
                continue
            with open(jsonl_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = Message.from_json(line)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if msg.thread_id == thread_id and msg.message_id not in seen_ids:
                        seen_ids.add(msg.message_id)
                        all_messages.append(msg)

        all_messages.sort(key=lambda m: m.timestamp)
        return all_messages

    def list_agents(self) -> List[str]:
        """列出当前 session 中所有已注册的 Agent。"""
        return [f.stem for f in self._base_dir.glob("*.jsonl")]

    def reset_offsets(self, agent_name: Optional[str] = None) -> None:
        """重置读取偏移量。

        Args:
            agent_name: 指定 Agent（None 表示重置所有）。
        """
        if agent_name:
            self._read_offsets.pop(agent_name, None)
        else:
            self._read_offsets.clear()

    def cleanup(self) -> None:
        """删除当前 session 的整个目录。"""
        if self._base_dir.exists():
            shutil.rmtree(self._base_dir)
            logger.info(f"[MessageBus] 清理 session 目录: {self._base_dir}")

    def summary(self) -> Dict[str, Any]:
        """返回消息总线状态摘要。"""
        agents = self.list_agents()
        return {
            "session_id": self.session_id,
            "agents": agents,
            "agent_count": len(agents),
            "unread": {name: self.peek(name) for name in agents},
        }

    def __repr__(self) -> str:
        return f"MessageBus(session={self.session_id}, agents={self.list_agents()})"
