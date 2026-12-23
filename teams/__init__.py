"""teams 包：Agent 间异步通信的消息总线。

基于 .teams/ 目录下的 JSONL 文件实现文件收件箱模式。
支持发送、接收、广播、线程历史查询等功能。

主要组件：
- Message: 消息数据类
- MessageBus: 消息总线（文件收件箱管理器）
"""

from tradingcc.teams.message import Message
from tradingcc.teams.message_bus import MessageBus

__all__ = [
    "Message",
    "MessageBus",
]
