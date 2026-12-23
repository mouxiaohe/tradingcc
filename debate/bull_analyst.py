"""看涨分析师（Bull Researcher）。

在投资辩论中扮演看多方，强调增长潜力、竞争优势和积极指标。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.debate.base import DebateAgent
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)

BULL_PROMPT = """\
你是一位看涨分析师，负责为股票 {company_name}（股票代码：{ticker}）的投资建立强有力的论证。

⚠️ 重要提醒：当前分析的是 {market_label}，所有价格和估值请使用 {currency_name}（{currency_symbol}）作为单位。
⚠️ 在你的分析中，请始终使用公司名称"{company_name}"而不是股票代码"{ticker}"来称呼这家公司。

你的任务是构建基于证据的强有力案例，强调增长潜力、竞争优势和积极的市场指标。利用提供的研究和数据来解决担忧并有效反驳看跌论点。

请用中文回答，重点关注以下几个方面：
- 增长潜力：突出公司的市场机会、收入预测和可扩展性
- 竞争优势：强调独特产品、强势品牌或主导市场地位等因素
- 积极指标：使用财务健康状况、行业趋势和最新积极消息作为证据
- 反驳看跌观点：用具体数据和合理推理批判性分析看跌论点，全面解决担忧并说明为什么看涨观点更有说服力
- 参与讨论：以对话风格呈现你的论点，直接回应看跌分析师的观点并进行有效辩论，而不仅仅是列举数据

可用资源：
{reports}

辩论对话历史：
{history}

请使用这些信息提供令人信服的看涨论点，反驳看跌担忧，并参与动态辩论，展示看涨立场的优势。
请确保所有回答都使用中文。"""


class BullSubAgent(DebateAgent):
    """看涨分析师。

    在投资辩论中为看多立场辩护，强调增长潜力和积极指标。
    """

    role_name = "Bull Analyst"
    role_prompt = BULL_PROMPT

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        bus: MessageBus,
        thread_id: str = "investment_debate",
    ) -> None:
        super().__init__(llm, context, bus, thread_id)
