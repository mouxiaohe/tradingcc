"""风险辩论工具。

主 Agent 通过此工具触发三方风险辩论（Risky/Safe/Neutral）。
辩论完成后，final_decision 自动写入 TradingContext。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from tradingcc.agent_loop.context import TradingContext
from tradingcc.agent_loop.tool import Tool
from tradingcc.debate.risk_leader import RiskLeader
from tradingcc.debate.risk_task_board import RiskTaskBoard

logger = logging.getLogger(__name__)


class RiskDebateTool(Tool):
    """启动三方风险辩论（Risky/Safe/Neutral）。

    在投资计划完成后，主 Agent 调用此工具启动风险评估。
    三位分析师通过 MessageBus 并行辩论，
    Leader 自主判断何时裁决，最终结果写入 context.final_decision。
    """

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        judge_llm: Any = None,
        max_rounds: int = 10,
        teams_dir: str = ".teams",
    ) -> None:
        self._llm = llm
        self._judge_llm = judge_llm or llm
        self._context = context
        self._max_rounds = max_rounds
        self._teams_dir = teams_dir

    @property
    def name(self) -> str:
        return "start_risk_debate"

    @property
    def description(self) -> str:
        return (
            "启动三方风险辩论（激进/保守/中立分析师）。"
            "在交易计划完成后调用此工具，对计划进行风险评估。"
            "三位分析师将并行辩论，Leader 自主判断何时裁决。"
            "辩论结果会自动保存到 TradingContext.final_decision。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "max_rounds": {
                    "type": "integer",
                    "description": (
                        "最大辩论轮数。"
                        "Leader 会根据辩论充分程度自主决定是否提前裁决。"
                        "默认 10 轮。"
                    ),
                    "default": self._max_rounds,
                },
            },
            "required": [],
        }

    def execute(self, max_rounds: Optional[int] = None) -> str:
        """执行三方风险辩论。

        Args:
            max_rounds: 覆盖默认轮数。

        Returns:
            风险决策文本。
        """
        rounds = max_rounds or self._max_rounds

        trader_plan = self._context.trader_plan
        if not trader_plan:
            return "错误: 交易计划（trader_plan）尚未生成，无法启动风险辩论。"

        logger.info(
            f"[RiskDebateTool] 启动风险辩论: "
            f"{self._context.company}, max_rounds={rounds}"
        )

        try:
            task_board = RiskTaskBoard()
            task_board.generate_tasks(trader_plan, self._llm)
            logger.info(
                f"[RiskDebateTool] 生成 {len(task_board.tasks)} 个风险任务"
            )

            leader = RiskLeader(
                llm=self._llm,
                context=self._context,
                task_board=task_board,
                judge_llm=self._judge_llm,
                max_rounds=rounds,
                teams_dir=self._teams_dir,
            )
            decision = leader.run()
            leader.cleanup()

            # 保存风险决策到 context
            self._context.final_decision = decision
            self._context.risk_debate.judge_decision = decision

            logger.info(
                f"[RiskDebateTool] 风险决策已保存 ({len(decision)} 字)"
            )
            return decision
        except Exception as e:
            logger.error(f"[RiskDebateTool] 风险辩论失败: {e}", exc_info=True)
            return f"错误: 风险辩论执行失败: {e}"
