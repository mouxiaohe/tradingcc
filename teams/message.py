"""消息数据模型。

定义 Agent 间通信的消息格式。
每条消息序列化为 JSONL 文件中的一行 JSON 对象。
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class Message:
    """Agent 间通信的消息单元。

    Attributes:
        sender: 发送者标识（如 "main_agent", "bull_researcher"）。
        recipient: 接收者标识（如 "bear_researcher", "all" 表示广播）。
        msg_type: 消息类型（如 "debate", "report", "shutdown", "plan_approval"）。
        payload: 消息内容（自由格式字典）。
        thread_id: 所属线程/会话标识（如 "investment_debate", "risk_debate"）。
        message_id: 全局唯一消息 ID。
        timestamp: ISO 8601 格式的时间戳。
        round_num: 辩论轮次（仅辩论消息使用）。
    """

    sender: str
    recipient: str
    msg_type: str
    payload: Dict[str, Any] = field(default_factory=dict)
    thread_id: str = "default"
    message_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    round_num: int = 0

    def to_json(self) -> str:
        """序列化为 JSON 字符串（一行）。"""
        import json
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> Message:
        """从 JSON 字符串反序列化。"""
        import json
        data = json.loads(line)
        return cls(**data)

    @classmethod
    def create(
        cls,
        sender: str,
        recipient: str,
        content: str,
        msg_type: str = "debate",
        thread_id: str = "default",
        round_num: int = 0,
        **extra_payload: Any,
    ) -> Message:
        """便捷创建方法。

        Args:
            sender: 发送者。
            recipient: 接收者。
            content: 文本内容（存入 payload["content"]）。
            msg_type: 消息类型。
            thread_id: 线程标识。
            round_num: 辩论轮次。
            **extra_payload: 额外字段合并到 payload。

        Returns:
            新 Message 实例。
        """
        payload = {"content": content, **extra_payload}
        return cls(
            sender=sender,
            recipient=recipient,
            msg_type=msg_type,
            payload=payload,
            thread_id=thread_id,
            round_num=round_num,
        )

    @property
    def content(self) -> str:
        """快捷获取 payload 中的 content 字段。"""
        return self.payload.get("content", "")

    def __repr__(self) -> str:
        return (
            f"Message({self.sender} -> {self.recipient}, "
            f"type={self.msg_type}, round={self.round_num}, "
            f"len={len(self.content)})"
        )
