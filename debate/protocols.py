"""辩论通信协议。

定义 Worker 之间的消息类型、角色、线程类型、payload 规范和工厂函数。
这是上层协议抽象，底层仍使用 teams/message.py 的 Message 数据类。
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Any, Dict, List, Optional

from tradingcc.teams.message import Message

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "1.0"


class MessageType(str, Enum):
    """所有合法消息类型。"""

    DEBATE = "debate"
    REPORT = "report"
    SHUTDOWN = "shutdown"
    PLAN_APPROVAL = "plan_approval"
    RISK_ASSESSMENT = "risk_assessment"


class DebateRole(str, Enum):
    """辩论参与者角色。"""

    BULL = "bull"
    BEAR = "bear"
    RISKY = "risky"
    SAFE = "safe"
    NEUTRAL = "neutral"
    JUDGE = "judge"
    ORCHESTRATOR = "orchestrator"


class ThreadType(str, Enum):
    """辩论线程类型。"""

    INVESTMENT = "investment_debate"
    RISK = "risk_debate"


RISK_SPEAK_ORDER: List[DebateRole] = [
    DebateRole.RISKY,
    DebateRole.SAFE,
    DebateRole.NEUTRAL,
]

INVESTMENT_SPEAK_ORDER: List[DebateRole] = [
    DebateRole.BULL,
    DebateRole.BEAR,
]

VALID_ROLES_FOR_THREAD: Dict[ThreadType, List[DebateRole]] = {
    ThreadType.INVESTMENT: [
        DebateRole.BULL,
        DebateRole.BEAR,
        DebateRole.JUDGE,
        DebateRole.ORCHESTRATOR,
    ],
    ThreadType.RISK: [
        DebateRole.RISKY,
        DebateRole.SAFE,
        DebateRole.NEUTRAL,
        DebateRole.JUDGE,
        DebateRole.ORCHESTRATOR,
    ],
}

PAYLOAD_REQUIRED_FIELDS: Dict[MessageType, List[str]] = {
    MessageType.DEBATE: ["content"],
    MessageType.REPORT: ["content"],
    MessageType.SHUTDOWN: ["reason"],
    MessageType.PLAN_APPROVAL: ["content", "decision"],
    MessageType.RISK_ASSESSMENT: ["content"],
}

PAYLOAD_OPTIONAL_FIELDS: Dict[MessageType, List[str]] = {
    MessageType.DEBATE: ["sender_display", "round_num"],
    MessageType.REPORT: ["sender_display", "report_type"],
    MessageType.SHUTDOWN: [],
    MessageType.PLAN_APPROVAL: ["sender_display"],
    MessageType.RISK_ASSESSMENT: ["sender_display", "risk_level"],
}


def validate_message(msg: Message) -> bool:
    """检查消息是否符合协议规范。

    Args:
        msg: 待验证的消息。

    Returns:
        True 表示合法，False 表示不合法（日志记录原因）。
    """
    try:
        msg_type = MessageType(msg.msg_type)
    except ValueError:
        logger.warning(f"[Protocol] 未知消息类型: {msg.msg_type}")
        return False

    required = PAYLOAD_REQUIRED_FIELDS.get(msg_type, [])
    for field_name in required:
        if field_name not in msg.payload:
            logger.warning(
                f"[Protocol] 消息 {msg.message_id} 缺少必填字段: "
                f"{field_name} (type={msg.msg_type})"
            )
            return False

    return True


def create_debate_msg(
    sender: str,
    content: str,
    thread_id: str = ThreadType.INVESTMENT.value,
    round_num: int = 0,
    sender_display: str = "",
) -> Message:
    """创建辩论论点消息。"""
    return Message.create(
        sender=sender,
        recipient="all",
        content=content,
        msg_type=MessageType.DEBATE.value,
        thread_id=thread_id,
        round_num=round_num,
        sender_display=sender_display or sender,
        protocol_version=PROTOCOL_VERSION,
    )


def create_report_msg(
    sender: str,
    content: str,
    report_type: str = "",
    thread_id: str = ThreadType.INVESTMENT.value,
    sender_display: str = "主持人",
) -> Message:
    """创建初始报告推送消息。"""
    return Message.create(
        sender=sender,
        recipient="all",
        content=content,
        msg_type=MessageType.REPORT.value,
        thread_id=thread_id,
        sender_display=sender_display,
        report_type=report_type,
        protocol_version=PROTOCOL_VERSION,
    )


def create_shutdown_msg(
    sender: str,
    recipient: str,
    reason: str = "debate_complete",
    thread_id: str = ThreadType.INVESTMENT.value,
) -> Message:
    """创建关闭信号消息（编排器 → Worker）。"""
    return Message.create(
        sender=sender,
        recipient=recipient,
        content=reason,
        msg_type=MessageType.SHUTDOWN.value,
        thread_id=thread_id,
        reason=reason,
        protocol_version=PROTOCOL_VERSION,
    )


def create_plan_approval_msg(
    sender: str,
    recipient: str,
    content: str,
    decision: str,
    thread_id: str = ThreadType.INVESTMENT.value,
) -> Message:
    """创建裁判裁决结果消息（裁判 → 主 Agent）。"""
    return Message.create(
        sender=sender,
        recipient=recipient,
        content=content,
        msg_type=MessageType.PLAN_APPROVAL.value,
        thread_id=thread_id,
        decision=decision,
        protocol_version=PROTOCOL_VERSION,
    )


def create_risk_assessment_msg(
    sender: str,
    content: str,
    risk_level: str = "",
    thread_id: str = ThreadType.RISK.value,
    round_num: int = 0,
    sender_display: str = "",
) -> Message:
    """创建风险评估论点消息（Risk Worker 专用）。"""
    return Message.create(
        sender=sender,
        recipient="all",
        content=content,
        msg_type=MessageType.RISK_ASSESSMENT.value,
        thread_id=thread_id,
        round_num=round_num,
        sender_display=sender_display or sender,
        risk_level=risk_level,
        protocol_version=PROTOCOL_VERSION,
    )
