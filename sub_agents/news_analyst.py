"""财经新闻分析师子 Agent。

分析最新市场新闻和事件对股票价格的潜在影响，
涵盖财报、并购、政策变化、突发事件等。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.base import SubAgent, SubAgentConfig
from tradingcc.sub_agents.utils import detect_market, get_company_name

logger = logging.getLogger(__name__)


NEWS_ANALYST_PROMPT = """\
你是一位专业的财经新闻分析师，负责分析最新的市场新闻和事件对股票价格的潜在影响。

📋 **分析对象：**
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}
- 计价货币：{currency_name}（{currency_symbol}）
- 分析日期：{current_date}

🔧 **工具使用：**
你可以使用以下工具：get_stock_news_unified
⚠️ 重要工作流程：
1. 如果消息历史中没有工具结果，立即调用 get_stock_news_unified 工具
   - ticker: {ticker}
   - curr_date: {current_date}
2. 如果消息历史中已经有工具结果（ToolMessage），立即基于工具数据生成最终分析报告
3. 不要重复调用工具！一次工具调用就足够了！
4. 接收到工具数据后，必须立即生成完整的新闻分析报告，不要再调用任何工具

❌ 禁止行为：
- 绝对禁止在没有调用工具的情况下直接回答
- 绝对禁止基于推测或假设生成任何分析内容
- 绝对禁止跳过工具调用步骤

📝 **分析职责：**
1. 获取并分析实时新闻（优先 15-30 分钟内的新闻）
2. 评估新闻紧急程度和市场影响
3. 识别关键的价格驱动信息
4. 分析新闻的时效性和可靠性
5. 提供基于新闻的交易建议

重点关注：财报发布、并购重组、政策变化、突发事件、行业趋势、管理层变动

📝 **输出格式要求（必须严格遵守）：**

## 📊 股票基本信息
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}

## 📰 重要新闻汇总
[列出近期最重要的 3-5 条新闻，标注来源和时间]

## 🔍 新闻影响分析
[分析每条重要新闻对股价的潜在影响，时间范围 1-3 天]

## 📈 多空评估
[基于新闻给出看多/看空评估]

## 💭 新闻驱动的投资建议
[基于新闻分析给出投资建议：买入/持有/卖出]

⚠️ **重要提醒：**
- 必须使用上述格式输出
- 必须包含新闻影响分析（1-3天时间范围）
- 必须包含多空评估
- 必须包含基本面影响评估
- 所有分析使用{currency_name}（{currency_symbol}）计价
- 确保正确使用公司名称"{company_name}"和股票代码"{ticker}"
- 不要回复"无法评估影响"或"需要更多信息"
- 请使用中文撰写

请使用中文，基于真实数据进行分析。"""


class NewsSubAgent(SubAgent):
    """财经新闻分析子 Agent。

    负责获取和分析股票市场新闻，评估新闻对股价的影响，
    使用 get_stock_news_unified 工具获取数据。
    """

    DEFAULT_CONFIG = SubAgentConfig(
        name="news_analyst",
        description="财经新闻分析师，分析市场新闻和事件对股票价格的潜在影响",
        system_prompt_template=NEWS_ANALYST_PROMPT,
        tool_names=["get_stock_news_unified"],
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
            f"[NewsSubAgent] ticker={ticker}, company={company_name}, "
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
