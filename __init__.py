"""TradingAgents-CN 动态 Agent Loop 框架

基于 Claude Code 架构模式：messages[] -> LLM -> stop_reason -> 工具执行/退出
"""

__version__ = "0.3.0"

from tradingcc.config import (
    TradingCCConfig,
    LLMConfig,
    load_config,
    get_config,
    create_llm,
)

__all__ = [
    "TradingCCConfig",
    "LLMConfig",
    "load_config",
    "get_config",
    "create_llm",
]
