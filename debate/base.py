"""辩论 Agent 基类。

通过 MessageBus 通信的轻量 LLM 代理，
不依赖 agent_loop 工具调用，每次 turn 直接调用 LLM 生成论点。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.sub_agents.utils import detect_market, get_company_name
from tradingcc.teams.message import Message
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)


class DebateAgent:
    """辩论 Agent 基类。

    通过 MessageBus 接收消息，直接调用 LLM 生成回复。
    不使用 agent_loop 工具调用机制——辩论 Agent 只需阅读报告和历史并产生论点。
    """

    role_name: str = "Analyst"
    role_prompt: str = ""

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
        self.agent_name = self.role_name.lower().replace(" ", "_")
        self.bus.register_agent(self.agent_name)

    def _get_market_info(self) -> Dict[str, Any]:
        ticker = self.context.company
        market_info = detect_market(ticker)
        company_name = get_company_name(ticker, market_info)
        return {
            "ticker": ticker,
            "company_name": company_name,
            "market_name": market_info["market_name"],
            "currency_name": market_info["currency_name"],
            "currency_symbol": market_info["currency_symbol"],
            "current_date": self.context.trade_date,
        }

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
        messages = self.bus.query(self.agent_name, thread_id=self.thread_id)
        lines = []
        for msg in messages:
            sender = msg.payload.get("sender_display", msg.sender)
            lines.append(f"{sender}: {msg.content}")
        return "\n".join(lines) if lines else "（辩论尚未开始）"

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
            reports=self._format_reports(),
            history=self._format_history(),
        )

    def generate_argument(self, task_description: str = "") -> str:
        """读取收件箱、构建上下文、调用 LLM 生成论点。

        Returns:
            LLM 生成的论点文本。
        """
        system_prompt = self.build_system_prompt()
        history = self._format_history()

        if not task_description:
            if history and history != "（辩论尚未开始）":
                task_description = "请根据以上辩论历史，给出你的论点。"
            else:
                task_description = "请阅读以上报告，给出你的初始论点。"

        user_msg = (
            f"辩论历史：\n{history}\n\n"
            f"任务：{task_description}\n\n"
            f"请用中文给出你的论点。"
        )

        messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
        response = self.llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)

        logger.info(f"[{self.role_name}] 生成论点: {len(content)} 字")
        return content

    def send_argument(self, content: str, round_num: int = 0) -> None:
        """将论点发送到消息总线（广播到同 thread 的所有 Agent）。"""
        msg = Message.create(
            sender=self.agent_name,
            recipient="all",
            content=content,
            msg_type="debate",
            thread_id=self.thread_id,
            round_num=round_num,
            sender_display=self.role_name,
        )
        self.bus.send(msg)

    def receive_messages(self) -> List[Message]:
        """接收并消费收件箱中的新消息。"""
        return self.bus.receive(self.agent_name)
