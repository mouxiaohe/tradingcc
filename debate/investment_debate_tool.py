"""投资辩论工具。

主 Agent 通过此工具触发 Bull vs Bear 投资辩论。
辩论完成后，investment_plan 自动写入 TradingContext。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from tradingcc.agent_loop.context import TradingContext
from tradingcc.agent_loop.tool import Tool
from tradingcc.debate.orchestrator import DebateOrchestrator

logger = logging.getLogger(__name__)


class InvestmentDebateTool(Tool):
    """启动投资辩论（Bull vs Bear）。

    在四份分析报告完成后，主 Agent 调用此工具启动投资辩论。
    Bull（看涨）和 Bear（看跌）将通过 MessageBus 交替辩论，
    达到指定轮数后由裁判生成投资计划。
    """

    def __init__(
        self,
        debate_llm: Any,
        context: TradingContext,
        judge_llm: Any = None,
        max_rounds: int = 1,
        teams_dir: str = ".teams",
    ) -> None:
        self._debate_llm = debate_llm
        self._judge_llm = judge_llm or debate_llm
        self._context = context
        self._max_rounds = max_rounds
        self._teams_dir = teams_dir

    @property
    def name(self) -> str:
        return "start_investment_debate"

    @property
    def description(self) -> str:
        return (
            "启动投资辩论（Bull vs Bear）。"
            "在四份分析报告（市场、情绪、新闻、基本面）完成后调用此工具。"
            "看涨分析师和看跌分析师将进行多轮辩论，"
            "最后由裁判综合双方论点生成投资计划。"
            "辩论结果会自动保存到 TradingContext.investment_plan。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "max_rounds": {
                    "type": "integer",
                    "description": (
                        "最大辩论轮数（每轮 = Bull + Bear 各一次发言）。"
                        "默认 1 轮（2 次发言），建议不超过 3 轮。"
                    ),
                    "default": self._max_rounds,
                },
            },
            "required": [],
        }

    def execute(self, max_rounds: Optional[int] = None) -> str:
        """执行投资辩论。

        Args:
            max_rounds: 覆盖默认轮数。

        Returns:
            投资计划文本。
        """
        rounds = max_rounds or self._max_rounds

        missing = [
            k for k in ("market", "sentiment", "news", "fundamentals")
            if not self._context.get_report(k)
        ]
        if missing:
            return f"错误: 以下报告尚未完成，无法启动辩论: {missing}"

        logger.info(
            f"[InvestmentDebateTool] 启动辩论: "
            f"{self._context.company}, rounds={rounds}"
        )

        try:
            orchestrator = DebateOrchestrator(
                context=self._context,
                debate_llm=self._debate_llm,
                judge_llm=self._judge_llm,
                max_rounds=rounds,
                teams_dir=self._teams_dir,
            )
            result = orchestrator.run()

            # 保存投资计划到 context
            self._context.investment_plan = result.investment_plan
            self._context.investment_debate.judge_decision = result.investment_plan
            # trader_plan 用于风险辩论输入
            self._context.trader_plan = result.investment_plan

            logger.info(
                f"[InvestmentDebateTool] 投资计划已保存 ({len(result.investment_plan)} 字)"
            )
            return result.investment_plan
        except Exception as e:
            logger.error(f"[InvestmentDebateTool] 辩论失败: {e}")
            return f"错误: 投资辩论执行失败: {e}"
