"""debate 包：投资辩论系统。

用 MessageBus 替代原有的固定辩论 DAG，
实现 Bull vs Bear 交替辩论 + 裁判裁决流程。

主要组件：
- DebateAgent: 辩论 Agent 基类（通过 MessageBus 通信）
- BullSubAgent / BearSubAgent: 看涨/看跌分析师
- ResearchManager: 裁判（生成 investment_plan）
- DebateOrchestrator: 辩论编排器
- InvestmentDebateTool: 主 Agent 触发辩论的工具
"""

from tradingcc.debate.base import DebateAgent
from tradingcc.debate.bear_analyst import BearSubAgent
from tradingcc.debate.bull_analyst import BullSubAgent
from tradingcc.debate.investment_debate_tool import InvestmentDebateTool
from tradingcc.debate.judge import ResearchManager
from tradingcc.debate.orchestrator import DebateOrchestrator, DebateResult
from tradingcc.debate.protocols import (
    DebateRole,
    INVESTMENT_SPEAK_ORDER,
    MessageType,
    RISK_SPEAK_ORDER,
    ThreadType,
    VALID_ROLES_FOR_THREAD,
    create_debate_msg,
    create_plan_approval_msg,
    create_report_msg,
    create_risk_assessment_msg,
    create_shutdown_msg,
    validate_message,
)
from tradingcc.debate.risk_debate_tool import RiskDebateTool
from tradingcc.debate.risk_task_board import RiskTask, RiskTaskBoard
from tradingcc.debate.risk_worker import RiskWorker
from tradingcc.debate.risk_leader import RiskLeader

__all__ = [
    "DebateAgent",
    "BullSubAgent",
    "BearSubAgent",
    "ResearchManager",
    "DebateOrchestrator",
    "DebateResult",
    "InvestmentDebateTool",
    "RiskDebateTool",
    "DebateRole",
    "MessageType",
    "ThreadType",
    "RISK_SPEAK_ORDER",
    "INVESTMENT_SPEAK_ORDER",
    "VALID_ROLES_FOR_THREAD",
    "validate_message",
    "create_debate_msg",
    "create_report_msg",
    "create_shutdown_msg",
    "create_plan_approval_msg",
    "create_risk_assessment_msg",
    "RiskTask",
    "RiskTaskBoard",
    "RiskWorker",
    "RiskLeader",
]
