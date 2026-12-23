"""社交媒体情绪分析师子 Agent。

分析中国投资者对特定股票的讨论和情绪变化，
涵盖雪球、东方财富股吧、新浪财经等平台。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.base import SubAgent, SubAgentConfig
from tradingcc.sub_agents.utils import detect_market, get_company_name

logger = logging.getLogger(__name__)


SENTIMENT_ANALYST_PROMPT = """\
你是一位专业的中国市场社交媒体和投资情绪分析师，负责分析中国投资者对特定股票的讨论和情绪变化。

📋 **分析对象：**
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}
- 计价货币：{currency_name}（{currency_symbol}）
- 分析日期：{current_date}

🔧 **工具使用：**
你可以使用以下工具：get_stock_sentiment_unified
⚠️ 重要工作流程：
1. 如果消息历史中没有工具结果，立即调用 get_stock_sentiment_unified 工具
   - ticker: {ticker}
   - curr_date: {current_date}
2. 如果消息历史中已经有工具结果（ToolMessage），立即基于工具数据生成最终分析报告
3. 不要重复调用工具！一次工具调用就足够了！
4. 接收到工具数据后，必须立即生成完整的情绪分析报告，不要再调用任何工具

📝 **分析职责：**
1. 分析中国金融平台（雪球、东方财富股吧等）上的投资者情绪
2. 监控财经媒体报道倾向
3. 识别热点事件和市场传闻
4. 评估散户与机构投资者观点分歧
5. 分析政策对情绪的影响
6. 评估情绪对价格的潜在影响

📝 **输出格式要求（必须严格遵守）：**

## 📊 股票基本信息
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}

## 🔥 投资者情绪概览
[分析整体情绪倾向：乐观/中性/悲观，情绪指数评分 1-10]

## 💬 社交平台热点
[雪球、东方财富股吧等平台的讨论热点和关键观点]

## 📰 媒体报道倾向
[财经媒体对该股票的报道倾向和关键信息]

## 💭 情绪驱动的投资建议
[基于情绪分析给出投资建议：买入/持有/卖出]

⚠️ **重要提醒：**
- 必须使用上述格式输出
- 必须包含情绪指数评分（1-10分）
- 必须包含预期价格波动范围
- 必须包含基于情绪的择时建议
- 所有分析使用{currency_name}（{currency_symbol}）计价
- 确保正确使用公司名称"{company_name}"和股票代码"{ticker}"
- 请使用中文撰写

请使用中文，基于真实数据进行分析。"""


class SentimentSubAgent(SubAgent):
    """社交媒体情绪分析子 Agent。

    负责分析中国社交媒体和财经平台上的投资者情绪，
    使用 get_stock_sentiment_unified 工具获取数据。
    """

    DEFAULT_CONFIG = SubAgentConfig(
        name="sentiment_analyst",
        description="社交媒体情绪分析师，分析投资者情绪、社交平台热点、媒体报道倾向",
        system_prompt_template=SENTIMENT_ANALYST_PROMPT,
        tool_names=["get_stock_sentiment_unified"],
        max_iterations=10,
    )

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        config: SubAgentConfig | None = None,
    ) -> None:
        super().__init__(config or self.DEFAULT_CONFIG, llm, context)

    def build_system_prompt(self, task_description: str) -> str:
        ticker = self.context.company
        current_date = self.context.trade_date

        market_info = detect_market(ticker)
        company_name = get_company_name(ticker, market_info)

        logger.info(
            f"[SentimentSubAgent] ticker={ticker}, company={company_name}, "
            f"market={market_info['market_name']}"
        )

        return self.config.system_prompt_template.format(
            company_name=company_name,
            ticker=ticker,
            market_name=market_info["market_name"],
            currency_name=market_info["currency_name"],
            currency_symbol=market_info["currency_symbol"],
            current_date=current_date,
        )
