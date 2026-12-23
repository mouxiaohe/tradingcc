"""sub_agents 包：子 Agent 基础设施和专业分析师子 Agent。

提供：
- SubAgent / SubAgentConfig / SubAgentRegistry: 子 Agent 抽象和注册中心
- TaskTool: 主 Agent 调用子 Agent 的桥梁
- MarketSubAgent: 技术分析子 Agent
- SentimentSubAgent: 社交媒体情绪分析子 Agent
- NewsSubAgent: 财经新闻分析子 Agent
- FundamentalsSubAgent: 基本面分析子 Agent
- register_all_sub_agents(): 一键注册全部子 Agent
"""

from __future__ import annotations

from typing import Any, Optional

from tradingcc.sub_agents.base import SubAgent, SubAgentConfig, SubAgentRegistry
from tradingcc.sub_agents.task_tool import TaskTool
from tradingcc.sub_agents.market_analyst import MarketSubAgent
from tradingcc.sub_agents.sentiment_analyst import SentimentSubAgent
from tradingcc.sub_agents.news_analyst import NewsSubAgent
from tradingcc.sub_agents.fundamentals_analyst import FundamentalsSubAgent


def register_all_sub_agents(
    registry: SubAgentRegistry,
    llm: Any,
    context: Any,
    config: Optional[Any] = None,
) -> int:
    """一键注册全部 4 个分析师子 Agent。

    Args:
        registry: SubAgentRegistry 实例。
        llm: LangChain ChatModel 实例。
        context: TradingContext 实例。
        config: AgentLoopConfig（可选，目前未使用，子 Agent 使用各自的 max_iterations）。

    Returns:
        注册的子 Agent 数量。
    """
    agents = [
        MarketSubAgent(llm=llm, context=context),
        SentimentSubAgent(llm=llm, context=context),
        NewsSubAgent(llm=llm, context=context),
        FundamentalsSubAgent(llm=llm, context=context),
    ]
    for agent in agents:
        registry.register(agent)
    return len(agents)


__all__ = [
    "SubAgent",
    "SubAgentConfig",
    "SubAgentRegistry",
    "TaskTool",
    "MarketSubAgent",
    "SentimentSubAgent",
    "NewsSubAgent",
    "FundamentalsSubAgent",
    "register_all_sub_agents",
]
