"""投资辩论裁判（Research Manager）。

在辩论结束后评估双方论点，做出买入/卖出/持有决策，
并生成详细的投资计划（含目标价格分析）。
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from langchain_core.messages import HumanMessage, SystemMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.utils import detect_market, get_company_name
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)


JUDGE_PROMPT = """\
作为投资组合经理和辩论主持人，您的职责是批判性地评估这轮辩论并做出明确决策：支持看跌分析师、看涨分析师，或者仅在基于所提出论点有强有力理由时选择持有。

简洁地总结双方的关键观点，重点关注最有说服力的证据或推理。您的建议——买入、卖出或持有——必须明确且可操作。避免仅仅因为双方都有有效观点就默认选择持有；要基于辩论中最强有力的论点做出承诺。

此外，为交易员制定详细的投资计划。这应该包括：

您的建议：基于最有说服力论点的明确立场。
理由：解释为什么这些论点导致您的结论。
战略行动：实施建议的具体步骤。
📊 目标价格分析：基于所有可用报告（基本面、新闻、情绪），提供全面的目标价格区间和具体价格目标。考虑：
- 基本面报告中的基本估值
- 新闻对价格预期的影响
- 情绪驱动的价格调整
- 技术支撑/阻力位
- 风险调整价格情景（保守、基准、乐观）
- 价格目标的时间范围（1个月、3个月、6个月）
💰 您必须提供具体的目标价格 - 不要回复"无法确定"或"需要更多信息"。

⚠️ 重要提醒：当前分析的是 {market_label}，所有价格和估值请使用 {currency_name}（{currency_symbol}）作为单位。

以下是综合分析报告：
{reports}

以下是辩论：
{history}

请用中文撰写所有分析内容和建议。"""


class ResearchManager:
    """投资辩论裁判。

    读取辩论历史和四份报告，调用 LLM 做出裁决，
    生成 investment_plan 写入 TradingContext。
    """

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        bus: MessageBus,
        thread_id: str = "investment_debate",
    ) -> None:
        self.llm = llm
        self.context = context
        self.bus = bus
        self.thread_id = thread_id

    def _format_reports(self) -> str:
        labels = {
            "market": "市场研究报告",
            "sentiment": "社交媒体情绪报告",
            "news": "最新世界事务新闻",
            "fundamentals": "公司基本面报告",
        }
        parts = []
        for key, label in labels.items():
            content = self.context.get_report(key)
            if content:
                parts.append(f"【{label}】\n{content}")
        return "\n\n".join(parts) if parts else "（暂无报告）"

    def _format_history(self) -> str:
        history = self.bus.get_history(self.thread_id)
        lines = []
        for msg in history:
            sender = msg.payload.get("sender_display", msg.sender)
            lines.append(f"{sender}: {msg.content}")
        return "\n".join(lines) if lines else "（无辩论记录）"

    def judge(self) -> str:
        """执行裁决，生成投资计划。

        Returns:
            投资计划文本（同时写入 context.investment_plan）。
        """
        ticker = self.context.company
        market_info = detect_market(ticker)
        company_name = get_company_name(ticker, market_info)
        market_label = "中国A股" if market_info["is_china"] else "海外市场"

        system_prompt = JUDGE_PROMPT.format(
            market_label=market_label,
            currency_name=market_info["currency_name"],
            currency_symbol=market_info["currency_symbol"],
            reports=self._format_reports(),
            history=self._format_history(),
        )

        user_msg = (
            f"请对 {company_name}（{ticker}）的投资辩论做出裁决，"
            f"并生成详细的投资计划。"
        )

        messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
        response = self.llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)

        self.context.investment_debate.judge_decision = content
        self.context.investment_plan = content

        logger.info(f"[ResearchManager] 裁决完成: {len(content)} 字")
        return content
