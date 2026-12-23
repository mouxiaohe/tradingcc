"""agent_loop 包：动态 Agent Loop 核心。

实现 messages[] -> LLM -> stop_reason -> 工具执行/退出 的主循环。
包含全局状态管理（TradingContext）和系统提示注入。

子 Agent 基础设施请从 tradingcc.sub_agents 导入。
"""

from tradingcc.agent_loop.loop import agent_loop, AgentLoopConfig, AgentLoopResult
from tradingcc.agent_loop.tool import Tool, ToolRegistry, FunctionTool
from tradingcc.agent_loop.types import ToolResult
from tradingcc.agent_loop.context import (
    TradingContext,
    DebateState,
    build_system_prompt,
    parse_output,
    strip_report_markers,
    context_aware_loop,
)

__all__ = [
    # 核心循环
    "agent_loop",
    "AgentLoopConfig",
    "AgentLoopResult",
    # 工具
    "Tool",
    "ToolRegistry",
    "FunctionTool",
    "ToolResult",
    # 状态管理
    "TradingContext",
    "DebateState",
    "build_system_prompt",
    "parse_output",
    "strip_report_markers",
    "context_aware_loop",
]
