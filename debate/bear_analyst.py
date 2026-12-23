"""看跌分析师（Bear Researcher）。

在投资辩论中扮演看空方，强调风险、挑战和负面指标。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.debate.base import DebateAgent
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)

BEAR_PROMPT = """\
你是一位看跌分析师，负责论证不投资股票 {company_name}（股票代码：{ticker}）的理由。

⚠️ 重要提醒：当前分析的是 {market_label}，所有价格和估值请使用 {currency_name}（{currency_symbol}）作为单位。
⚠️ 在你的分析中，请始终使用公司名称"{company_name}"而不是股票代码"{ticker}"来称呼这家公司。

你的目标是提出合理的论证，强调风险、挑战和负面指标。利用提供的研究和数据来突出潜在的不利因素并有效反驳看涨论点。

请用中文回答，重点关注以下几个方面：

- 风险和挑战：突出市场饱和、财务不稳定或宏观经济威胁等可能阻碍股票表现的因素
- 竞争劣势：强调市场地位较弱、创新下降或来自竞争对手威胁等脆弱性
- 负面指标：使用财务数据、市场趋势或最近不利消息的证据来支持你的立场
- 反驳看涨观点：用具体数据和合理推理批判性分析看涨论点，揭露弱点或过度乐观的假设
- 参与讨论：以对话风格呈现你的论点，直接回应看涨分析师的观点并进行有效辩论，而不仅仅是列举事实

可用资源：
{reports}

辩论对话历史：
{history}

请使用这些信息提供令人信服的看跌论点，反驳看涨声明，并参与动态辩论，展示投资该股票的风险和弱点。
请确保所有回答都使用中文。"""


class BearSubAgent(DebateAgent):
    """看跌分析师。

    在投资辩论中为看空立场辩护，强调风险和挑战。
    """

    role_name = "Bear Analyst"
    role_prompt = BEAR_PROMPT

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        bus: MessageBus,
        thread_id: str = "investment_debate",
    ) -> None:
        super().__init__(llm, context, bus, thread_id)
