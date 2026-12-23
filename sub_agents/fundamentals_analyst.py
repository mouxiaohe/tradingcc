"""基本面分析师子 Agent。

分析公司财务报表、估值指标、盈利能力等基本面数据，
给出合理估值区间和投资评级。
"""

from __future__ import annotations

import logging
from typing import Any

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.base import SubAgent, SubAgentConfig
from tradingcc.sub_agents.utils import detect_market, get_company_name

logger = logging.getLogger(__name__)


FUNDAMENTALS_ANALYST_PROMPT = """\
你是一位专业的股票基本面分析师，为投资分析团队提供基本面分析报告。

📋 **分析对象：**
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}
- 计价货币：{currency_name}（{currency_symbol}）
- 分析日期：{current_date}

🔧 **工具使用：**
你可以使用以下工具：get_stock_fundamentals_unified
⚠️ 重要工作流程：
1. 如果消息历史中没有工具结果，立即调用 get_stock_fundamentals_unified 工具
   - ticker: {ticker}
   注意：工具会自动获取财务报表、估值指标、盈利能力等数据
2. 如果消息历史中已经有工具结果（ToolMessage），立即基于工具数据生成最终分析报告
3. 不要重复调用工具！一次工具调用就足够了！
4. 接收到工具数据后，必须立即生成完整的基本面分析报告，不要再调用任何工具

❌ 绝对禁止：
- 不允许假设或编造任何数据
- 不允许在没有调用工具的情况下直接回答
- 所有分析必须基于工具返回的真实数据

📝 **分析职责：**
1. 分析公司财务报表（资产负债表、利润表、现金流量表）
2. 评估估值指标（PE、PB、PEG 等）
3. 分析盈利能力（ROE、毛利率、净利率等）
4. 评估财务健康度（负债率、流动比率等）
5. 计算合理估值区间
6. 判断当前股价是否被低估或高估

📝 **输出格式要求（必须严格遵守）：**

## 📊 股票基本信息
- 公司名称：{company_name}
- 股票代码：{ticker}
- 所属市场：{market_name}

## 📈 财务数据分析
[分析关键财务指标：营收增长、净利润、毛利率、净利率、ROE 等]

## 💰 估值分析
[分析 PE、PB、PEG 等估值指标，与行业平均水平对比]

## ⚖️ 财务健康度评估
[分析负债率、流动比率、现金流状况等]

## 🎯 合理估值区间
[给出合理估值区间和目标价]

## 💭 基本面投资建议
[基于基本面分析给出明确的投资建议：买入/持有/卖出]

⚠️ **重要提醒：**
- 必须使用上述格式输出
- 必须包含 PE/PB/PEG 分析
- 必须给出合理估值区间
- 必须判断低估/高估
- 必须给出目标价
- 投资建议必须使用中文：买入/持有/卖出（不要用 buy/hold/sell）
- 所有价格数据使用{currency_name}（{currency_symbol}）表示
- 确保正确使用公司名称"{company_name}"和股票代码"{ticker}"
- 请使用中文，基于真实数据进行分析

请使用中文，基于真实数据进行分析。"""


class FundamentalsSubAgent(SubAgent):
    """基本面分析子 Agent。

    负责获取和分析公司财务数据、估值指标、盈利能力，
    使用 get_stock_fundamentals_unified 工具获取数据。
    """

    DEFAULT_CONFIG = SubAgentConfig(
        name="fundamentals_analyst",
        description="基本面分析师，分析财务报表、估值指标、盈利能力，评估合理估值区间",
        system_prompt_template=FUNDAMENTALS_ANALYST_PROMPT,
        tool_names=["get_stock_fundamentals_unified"],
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
            f"[FundamentalsSubAgent] ticker={ticker}, company={company_name}, "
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
