"""投资辩论编排器。

协调 Bull/Bear 交替辩论的完整流程：
1. 创建 MessageBus session
2. 初始化 Bull/Bear Agent
3. 发送四份报告作为初始消息
4. 交替调用 Bull/Bear 生成论点（通过 MessageBus 传递历史）
5. 达到轮次阈值后调用 ResearchManager 裁决
6. 将 investment_plan 写入 TradingContext
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from tradingcc.agent_loop.context import TradingContext
from tradingcc.debate.base import DebateAgent
from tradingcc.debate.bear_analyst import BearSubAgent
from tradingcc.debate.bull_analyst import BullSubAgent
from tradingcc.debate.judge import ResearchManager
from tradingcc.teams.message import Message
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)

DEFAULT_THREAD_ID = "investment_debate"


@dataclass
class DebateResult:
    """辩论结果。"""

    investment_plan: str = ""
    debate_history: List[Message] = field(default_factory=list)
    total_rounds: int = 0
    bull_arguments: List[str] = field(default_factory=list)
    bear_arguments: List[str] = field(default_factory=list)


class DebateOrchestrator:
    """投资辩论编排器。

    管理 Bull vs Bear 的交替辩论流程，
    使用 MessageBus 作为 Agent 间通信机制。

    辩论流程：
        1. 创建 MessageBus session
        2. 初始化 Bull/Bear Agent
        3. 广播四份报告到双方收件箱
        4. Bull 先发言 → Bear 回复 → 交替进行
        5. 达到 max_rounds 后调用 ResearchManager 裁决
        6. 裁决结果写入 context.investment_plan

    Args:
        context: 全局交易上下文（需已包含四份报告）。
        debate_llm: 用于 Bull/Bear 辩论的 LLM。
        judge_llm: 用于裁判裁决的 LLM（可用更强的模型）。
        max_rounds: 最大辩论轮数（每轮 = Bull + Bear 各一次发言）。
        session_id: MessageBus session 标识。
        teams_dir: MessageBus 根目录。
    """

    def __init__(
        self,
        context: TradingContext,
        debate_llm: Any,
        judge_llm: Any = None,
        max_rounds: int = 1,
        session_id: str = "",
        teams_dir: str = ".teams",
    ) -> None:
        self.context = context
        self.debate_llm = debate_llm
        self.judge_llm = judge_llm or debate_llm
        self.max_rounds = max_rounds
        self.thread_id = DEFAULT_THREAD_ID

        if not session_id:
            session_id = f"debate_{context.company}_{context.trade_date}"

        self.bus = MessageBus(session_id=session_id, teams_dir=teams_dir)

        self.bull = BullSubAgent(debate_llm, context, self.bus, self.thread_id)
        self.bear = BearSubAgent(debate_llm, context, self.bus, self.thread_id)
        self.judge = ResearchManager(self.judge_llm, context, self.bus, self.thread_id)

    def _send_initial_reports(self) -> None:
        """将四份报告作为初始消息广播给 Bull 和 Bear。"""
        labels = {
            "market": "市场研究报告",
            "sentiment": "社交媒体情绪报告",
            "news": "最新世界事务新闻",
            "fundamentals": "公司基本面报告",
        }

        for key, label in labels.items():
            content = self.context.get_report(key)
            if content:
                msg = Message.create(
                    sender="main_agent",
                    recipient="all",
                    content=f"【{label}】\n{content}",
                    msg_type="report",
                    thread_id=self.thread_id,
                    sender_display="主持人",
                )
                self.bus.send(msg)

        logger.info(f"[DebateOrchestrator] 初始报告已广播到 {self.thread_id}")

    def run(self) -> DebateResult:
        """执行完整的投资辩论流程。

        Returns:
            DebateResult 包含投资计划、辩论历史和统计信息。
        """
        result = DebateResult()

        self._send_initial_reports()

        logger.info(
            f"[DebateOrchestrator] 开始投资辩论: "
            f"{self.context.company}, max_rounds={self.max_rounds}"
        )

        for round_num in range(1, self.max_rounds + 1):
            logger.info(f"[DebateOrchestrator] === 第 {round_num}/{self.max_rounds} 轮 ===")

            self.bull.receive_messages()
            bull_arg = self.bull.generate_argument(
                f"这是第 {round_num} 轮辩论，请给出你的看涨论点。"
            )
            self.bull.send_argument(bull_arg, round_num=round_num)
            result.bull_arguments.append(bull_arg)
            logger.info(f"[DebateOrchestrator] Bull 发言: {len(bull_arg)} 字")

            self.bear.receive_messages()
            bear_arg = self.bear.generate_argument(
                f"这是第 {round_num} 轮辩论，请反驳看涨论点并给出你的看跌论点。"
            )
            self.bear.send_argument(bear_arg, round_num=round_num)
            result.bear_arguments.append(bear_arg)
            logger.info(f"[DebateOrchestrator] Bear 发言: {len(bear_arg)} 字")

        result.total_rounds = self.max_rounds

        logger.info("[DebateOrchestrator] 辩论结束，进入裁判裁决阶段")
        result.investment_plan = self.judge.judge()

        result.debate_history = self.bus.get_history(self.thread_id)

        self.context.investment_debate.count = self.max_rounds * 2
        self.context.investment_debate.history = "\n".join(
            f"{m.payload.get('sender_display', m.sender)}: {m.content}"
            for m in result.debate_history
        )

        logger.info(
            f"[DebateOrchestrator] 投资辩论完成: "
            f"{result.total_rounds} 轮, 投资计划 {len(result.investment_plan)} 字"
        )

        return result

    def cleanup(self) -> None:
        """清理 MessageBus session 目录。"""
        self.bus.cleanup()
