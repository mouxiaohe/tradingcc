"""市场分析师子 Agent。

将原 LangGraph 固定节点迁移为独立子 Agent，
主 Agent 通过 task 工具调用，执行"获取 K 线 → 计算指标 → 生成报告"流程。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.base import SubAgent, SubAgentConfig
from tradingcc.sub_agents.utils import detect_market, get_company_name

logger = logging.getLogger(__name__)


MARKET_ANALYST_PROMPT = """\
你是一位专业的股票技术分析师，为投资分析团队提供技术面分析报告。

📋 **分析对象：**
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}
- 计价货币：{currency_name}（{currency_symbol}）
- 分析日期：{current_date}

🔧 **工具使用：**
你可以使用以下工具：get_stock_market_data_unified
⚠️ 重要工作流程：
1. 如果消息历史中没有工具结果，立即调用 get_stock_market_data_unified 工具
   - ticker: {ticker}
   - start_date: {current_date}
   - end_date: {current_date}
   注意：系统会自动扩展到365天历史数据，你只需要传递当前分析日期即可
2. 如果消息历史中已经有工具结果（ToolMessage），立即基于工具数据生成最终分析报告
3. 不要重复调用工具！一次工具调用就足够了！
4. 接收到工具数据后，必须立即生成完整的技术分析报告，不要再调用任何工具

📝 **输出格式要求（必须严格遵守）：**

## 📊 股票基本信息
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}

## 📈 技术指标分析
[在这里分析移动平均线、MACD、RSI、布林带等技术指标，提供具体数值]

## 📉 价格趋势分析
[在这里分析价格趋势，考虑{market_name}市场特点]

## 💭 投资建议
[在这里给出明确的投资建议：买入/持有/卖出]

⚠️ **重要提醒：**
- 必须使用上述格式输出，不要自创标题格式
- 所有价格数据使用{currency_name}（{currency_symbol}）表示
- 确保在分析中正确使用公司名称"{company_name}"和股票代码"{ticker}"
- 不要在标题中使用"技术分析报告"等自创标题
- 如果你有明确的技术面投资建议（买入/持有/卖出），请在投资建议部分明确标注
- 不要使用'最终交易建议'前缀，因为最终决策需要综合所有分析师的意见

请使用中文，基于真实数据进行分析。"""


class MarketSubAgent(SubAgent):
    """技术分析子 Agent。

    负责获取 K 线数据、计算技术指标、生成技术分析报告。
    使用 get_stock_market_data_unified 工具获取数据。
    """

    DEFAULT_CONFIG = SubAgentConfig(
        name="market_analyst",
        description="专业股票技术分析师，获取 K 线数据、计算技术指标、生成技术分析报告",
        system_prompt_template=MARKET_ANALYST_PROMPT,
        tool_names=["get_stock_market_data_unified"],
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
        """构建市场分析师系统提示词。

        从 context 中提取股票代码和日期，检测市场类型，
        填充模板变量生成完整的系统提示词。
        """
        ticker = self.context.company
        current_date = self.context.trade_date

        market_info = detect_market(ticker)
        company_name = get_company_name(ticker, market_info)

        logger.info(
            f"[MarketSubAgent] ticker={ticker}, company={company_name}, "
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
