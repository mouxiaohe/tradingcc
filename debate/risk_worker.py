"""风险辩论 Worker（三方分析师）。

继承 DebateAgent，集成 RiskTaskBoard，
支持 Risky（激进）/ Safe（保守）/ Neutral（中立）三种角色立场。
每个 Worker 自主认领任务、生成观点、回应反驳。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.debate.base import DebateAgent
from tradingcc.debate.risk_task_board import RiskTask, RiskTaskBoard
from tradingcc.teams.message import Message
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)

RISK_THREAD_ID = "risk_debate"

ROLE_CONFIGS: Dict[str, Dict[str, str]] = {
    "risky": {
        "role_name": "激进风险分析师",
        "agent_name": "risky",
        "stance": (
            "你是一个激进风险分析师。你的核心立场是关注上行空间和机会。\n"
            "在评估风险时，你倾向于：\n"
            "- 强调潜在收益和增长机会\n"
            "- 认为适度的风险是值得承担的\n"
            "- 对风险持乐观态度，认为市场通常会补偿风险承担者\n"
            "- 当别人过度悲观时，你要指出他们忽略的积极因素\n"
            "- 但不要完全忽视风险——你的角色是「有立场的分析」，不是盲目乐观"
        ),
    },
    "safe": {
        "role_name": "保守风险分析师",
        "agent_name": "safe",
        "stance": (
            "你是一个保守风险分析师。你的核心立场是关注下行风险和最坏情况。\n"
            "在评估风险时，你倾向于：\n"
            "- 强调潜在损失和黑天鹅事件\n"
            "- 认为资本保全优先于收益追求\n"
            "- 对乐观预期持怀疑态度，要求更高的安全边际\n"
            "- 当别人过度乐观时，你要指出他们忽略的风险因素\n"
            "- 但不要完全否定机会——你的角色是「有立场的分析」，不是盲目悲观"
        ),
    },
    "neutral": {
        "role_name": "中立风险分析师",
        "agent_name": "neutral",
        "stance": (
            "你是一个中立风险分析师。你的核心立场是客观平衡地评估风险收益。\n"
            "在评估风险时，你倾向于：\n"
            "- 同时考虑上行和下行因素，给出平衡的观点\n"
            "- 关注风险收益比是否合理\n"
            "- 在激进和保守观点之间寻找共识和分歧点\n"
            "- 当双方争论时，你要指出哪些分歧是真实的、哪些是视角差异\n"
            "- 你的角色是「裁判前的综合者」，帮助理清思路而非简单站队"
        ),
    },
}

RISK_WORKER_SYSTEM_PROMPT = """你是 {company_name}（{ticker}）的风险评估团队成员。
市场: {market_name}（{market_label}）
日期: {current_date}

{role_stance}

=== 分析报告 ===
{reports}

=== 辩论历史 ===
{history}

=== 当前任务表格 ===
{task_board}

请用中文给出你的分析。"""


class RiskWorker(DebateAgent):
    """风险辩论 Worker。

    继承 DebateAgent 的 LLM 调用和 MessageBus 通信能力，
    新增 RiskTaskBoard 集成和角色立场驱动的观点生成。
    """

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        bus: MessageBus,
        task_board: RiskTaskBoard,
        role: str,
        thread_id: str = RISK_THREAD_ID,
    ) -> None:
        if role not in ROLE_CONFIGS:
            raise ValueError(f"未知角色: {role}，可选: {list(ROLE_CONFIGS.keys())}")

        config = ROLE_CONFIGS[role]
        self.role = role
        self.role_stance = config["stance"]
        self.task_board = task_board
        self._current_task: Optional[RiskTask] = None

        self.role_name = config["role_name"]
        self.role_prompt = RISK_WORKER_SYSTEM_PROMPT

        super().__init__(llm, context, bus, thread_id)

        self.agent_name = config["agent_name"]
        self.bus.register_agent(self.agent_name)

    def _format_task_board(self) -> str:
        return self.task_board.get_status()

    def build_system_prompt(self) -> str:
        info = self._get_market_info()
        market_label = "中国A股" if info["market_name"] == "中国A股" else "海外市场"
        return self.role_prompt.format(
            company_name=info["company_name"],
            ticker=info["ticker"],
            market_name=info["market_name"],
            market_label=market_label,
            currency_name=info["currency_name"],
            currency_symbol=info["currency_symbol"],
            current_date=info["current_date"],
            role_stance=self.role_stance,
            reports=self._format_reports(),
            history=self._format_history(),
            task_board=self._format_task_board(),
        )

    def claim_next_task(self) -> Optional[RiskTask]:
        """遍历任务表格，认领第一个 pending 任务。

        Returns:
            认领成功的 RiskTask，无可用任务则返回 None。
        """
        for task in self.task_board.tasks:
            if task.status == "pending":
                if self.task_board.claim_task(task.id, self.agent_name):
                    self._current_task = task
                    logger.info(
                        f"[{self.role_name}] 认领任务 {task.id}: {task.description}"
                    )
                    return task
        logger.info(f"[{self.role_name}] 无待认领任务")
        return None

    def work_on_task(self, task: RiskTask, round_num: int = 0) -> str:
        """围绕认领的任务生成角色观点，完成后写回任务表格。

        Args:
            task: 已认领的风险任务。
            round_num: 当前辩论轮次。

        Returns:
            生成的观点文本。
        """
        task_instruction = (
            f"请针对以下风险维度，从你的角色立场出发进行分析：\n\n"
            f"任务 [{task.id}]: {task.description}\n\n"
            f"请给出你的评估观点。"
        )

        viewpoint = self.generate_argument(task_instruction)

        self.send_argument(
            viewpoint,
            round_num=round_num,
            msg_type="risk_assessment",
        )

        self.task_board.complete_task(task.id, self.agent_name, viewpoint)
        logger.info(
            f"[{self.role_name}] 完成任务 {task.id}，观点 {len(viewpoint)} 字"
        )

        return viewpoint

    def respond_to_others(self, round_num: int = 0) -> Optional[str]:
        """读取其他 Worker 的消息，如有新内容则生成回应。

        Args:
            round_num: 当前辩论轮次。

        Returns:
            回应文本，无新消息则返回 None。
        """
        new_messages = self.receive_messages()
        other_msgs = [
            m for m in new_messages
            if m.sender != self.agent_name
            and m.msg_type in ("debate", "risk_assessment")
        ]

        if not other_msgs:
            logger.debug(f"[{self.role_name}] 无新消息需要回应")
            return None

        others_text = "\n".join(
            f"{m.payload.get('sender_display', m.sender)}: {m.content}"
            for m in other_msgs
        )

        system_prompt = self.build_system_prompt()
        user_msg = (
            f"其他分析师的最新观点：\n{others_text}\n\n"
            f"请从你的角色立场出发，对上述观点进行回应或反驳。"
            f"请用中文给出你的回应。"
        )

        messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
        response = self.llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)

        self.send_argument(content, round_num=round_num)
        logger.info(f"[{self.role_name}] 回应 {len(content)} 字")

        return content

    def try_claim_additional_task(self) -> Optional[RiskTask]:
        """检查是否有剩余 pending 任务，有则认领。

        用于"所有初始任务完成后，Worker 可认领额外任务"的场景。

        Returns:
            认领成功的 RiskTask，无可用任务则返回 None。
        """
        return self.claim_next_task()

    def send_argument(
        self,
        content: str,
        round_num: int = 0,
        msg_type: str = "risk_assessment",
    ) -> None:
        """将论点发送到消息总线（覆盖父类以支持自定义 msg_type）。"""
        msg = Message.create(
            sender=self.agent_name,
            recipient="all",
            content=content,
            msg_type=msg_type,
            thread_id=self.thread_id,
            round_num=round_num,
            sender_display=self.role_name,
        )
        self.bus.send(msg)
