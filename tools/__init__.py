"""tools 包：基础工具、金融数据工具、子 Agent 任务工具、任务规划工具、辩论工具和任务系统工具。

提供：
- register_basic_tools(): 注册 Bash/Read/Write/Edit 基础工具
- register_financial_tools(): 注册全量金融数据工具（21 个）
- register_task_tool(): 注册 TaskTool（主 Agent 调用子 Agent 的桥梁）
- register_todo_tool(): 注册 TodoWriteTool（主 Agent 任务规划与追踪）
- register_task_system_tools(): 注册 Task System 工具（claim_task / complete_task）
- register_investment_debate_tool(): 注册投资辩论工具（Bull vs Bear）
- register_risk_debate_tool(): 注册风险辩论工具（Risky/Safe/Neutral）
- register_all_tools(): 一次性注册所有工具
"""

from typing import Any, Optional

from tradingcc.agent_loop.tool import ToolRegistry

from tradingcc.tools.bash_tool import BashTool
from tradingcc.tools.read_tool import ReadTool
from tradingcc.tools.write_tool import WriteTool
from tradingcc.tools.edit_tool import EditTool
from tradingcc.tools.financial_tools import register_financial_tools
from tradingcc.tools.todo_tool import TodoWriteTool, TodoStore


def register_basic_tools(registry: ToolRegistry) -> None:
    """注册 Bash/Read/Write/Edit 基础工具。"""
    registry.register(BashTool())
    registry.register(ReadTool())
    registry.register(WriteTool())
    registry.register(EditTool())


def register_task_tool(registry: ToolRegistry, sub_agent_registry, context: Optional[Any] = None) -> None:
    """注册 TaskTool 到主 Agent 的工具 registry。

    Args:
        registry: 主 Agent 的 ToolRegistry。
        sub_agent_registry: SubAgentRegistry 实例（已注册子 Agent）。
        context: TradingContext 实例（可选，传入后子 Agent 报告会自动保存到 context）。
    """
    from tradingcc.sub_agents.task_tool import TaskTool

    registry.register(TaskTool(sub_agent_registry, context=context))


def register_todo_tool(registry: ToolRegistry, todo_store: Optional[TodoStore] = None) -> TodoStore:
    """注册 TodoWriteTool 到主 Agent 的工具 registry。

    Args:
        registry: 主 Agent 的 ToolRegistry。
        todo_store: TodoStore 实例（None 则自动创建新的）。

    Returns:
        使用的 TodoStore 实例（方便外部引用）。
    """
    if todo_store is None:
        todo_store = TodoStore()
    registry.register(TodoWriteTool(todo_store))
    return todo_store


def register_task_system_tools(
    registry: ToolRegistry, task_store: Optional[Any] = None
) -> Any:
    """注册 Task System 工具（create/list/claim/complete）到主 Agent 的工具 registry。

    Args:
        registry: 主 Agent 的 ToolRegistry。
        task_store: TaskStore 实例（None 则自动创建新的）。

    Returns:
        使用的 TaskStore 实例（方便外部引用）。
    """
    from tradingcc.task_system import (
        ClaimTaskTool,
        CompleteTaskTool,
        CreateTaskTool,
        ListTasksTool,
        TaskStore,
    )

    if task_store is None:
        task_store = TaskStore()
    registry.register(CreateTaskTool(task_store))
    registry.register(ListTasksTool(task_store))
    registry.register(ClaimTaskTool(task_store))
    registry.register(CompleteTaskTool(task_store))
    return task_store


def register_investment_debate_tool(
    registry: ToolRegistry,
    debate_llm: Any,
    context: Any,
    judge_llm: Any = None,
    max_rounds: int = 1,
    teams_dir: str = ".teams",
) -> None:
    """注册投资辩论工具到主 Agent 的工具 registry。

    Args:
        registry: 主 Agent 的 ToolRegistry。
        debate_llm: 用于 Bull/Bear 辩论的 LLM。
        context: TradingContext 实例。
        judge_llm: 用于裁判裁决的 LLM（None 则使用 debate_llm）。
        max_rounds: 默认最大辩论轮数。
        teams_dir: MessageBus 根目录。
    """
    from tradingcc.debate.investment_debate_tool import InvestmentDebateTool

    registry.register(
        InvestmentDebateTool(
            debate_llm=debate_llm,
            context=context,
            judge_llm=judge_llm,
            max_rounds=max_rounds,
            teams_dir=teams_dir,
        )
    )


def register_risk_debate_tool(
    registry: ToolRegistry,
    llm: Any,
    context: Any,
    judge_llm: Any = None,
    max_rounds: int = 10,
    teams_dir: str = ".teams",
) -> None:
    """注册风险辩论工具到主 Agent 的工具 registry。

    Args:
        registry: 主 Agent 的 ToolRegistry。
        llm: 用于 Worker 辩论的 LLM。
        context: TradingContext 实例。
        judge_llm: 用于 Leader 裁决的 LLM（None 则使用 llm）。
        max_rounds: 默认最大辩论轮数。
        teams_dir: MessageBus 根目录。
    """
    from tradingcc.debate.risk_debate_tool import RiskDebateTool

    registry.register(
        RiskDebateTool(
            llm=llm,
            context=context,
            judge_llm=judge_llm,
            max_rounds=max_rounds,
            teams_dir=teams_dir,
        )
    )


def register_all_tools(registry: ToolRegistry) -> int:
    """一次性注册所有工具（基础 + 金融数据）。

    注意：不包含 TaskTool 和 TodoWriteTool，需单独调用对应注册函数。

    Returns:
        总注册工具数量。
    """
    register_basic_tools(registry)
    financial_count = register_financial_tools(registry)
    total = len(registry)
    return total


__all__ = [
    "register_basic_tools",
    "register_financial_tools",
    "register_task_tool",
    "register_todo_tool",
    "register_task_system_tools",
    "register_investment_debate_tool",
    "register_risk_debate_tool",
    "register_all_tools",
    "BashTool",
    "ReadTool",
    "WriteTool",
    "EditTool",
    "TodoWriteTool",
    "TodoStore",
]
