"""全局状态迁移模块。

将原 AgentState TypedDict 拆解为：
1. TradingContext：独立的状态容器（context 字典）
2. System Prompt 注入：将状态摘要嵌入系统提示，LLM 始终感知当前进度
3. 输出解析：从 LLM 响应中提取报告/决策写回 context

原 AgentState 字段映射：
  company_of_interest  → context.company
  trade_date           → context.trade_date
  market_report        → context.reports["market"]
  sentiment_report     → context.reports["sentiment"]
  news_report          → context.reports["news"]
  fundamentals_report  → context.reports["fundamentals"]
  investment_debate_state → context.investment_debate
  investment_plan      → context.investment_plan
  trader_investment_plan  → context.trader_plan
  risk_debate_state    → context.risk_debate
  final_trade_decision → context.final_decision
  *_tool_call_count    → （由 agent_loop 自动管理，不再需要）
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from tradingcc.agent_loop.loop import AgentLoopConfig, AgentLoopResult, agent_loop
from tradingcc.agent_loop.tool import ToolRegistry
from tradingcc.tools.todo_tool import TodoStore

logger = logging.getLogger(__name__)

# 报告标记：LLM 输出中用此标记包裹报告内容，便于自动提取
REPORT_TAG = "REPORT"
DECISION_TAG = "DECISION"


@dataclass
class DebateState:
    """辩论状态（投资辩论 / 风险辩论）。"""

    history: str = ""
    current_response: str = ""
    count: int = 0
    judge_decision: str = ""


@dataclass
class TradingContext:
    """交易分析全局状态容器。

    替代原 AgentState TypedDict，以 dataclass 形式存储所有分析进度。
    通过 inject_to_prompt() 将摘要注入 system prompt，
    通过 parse_output() 从 LLM 响应中提取报告/决策。
    """

    company: str = ""
    trade_date: str = ""

    reports: Dict[str, str] = field(default_factory=dict)

    investment_debate: DebateState = field(default_factory=DebateState)
    investment_plan: str = ""
    trader_plan: str = ""

    risk_debate: DebateState = field(default_factory=DebateState)
    final_decision: str = ""

    extra: Dict[str, Any] = field(default_factory=dict)
    todo_store: TodoStore = field(default_factory=TodoStore)
    task_store: Any = field(default=None)
    memory_store: Any = field(default=None)
    session_memory_manager: Any = field(default=None)
    last_compact_at: str = ""
    background_manager: Any = field(default=None)
    background_results: Dict[str, Any] = field(default_factory=dict)

    @property
    def session_memory(self) -> str:
        """获取当前会话记忆摘要。"""
        if self.session_memory_manager is not None:
            return self.session_memory_manager.get()
        return ""

    # 报告字段名 → 中文标签
    REPORT_LABELS = {
        "market": "市场分析",
        "sentiment": "情绪分析",
        "news": "新闻分析",
        "fundamentals": "基本面分析",
    }

    def set_report(self, report_type: str, content: str) -> None:
        """存储分析报告。"""
        self.reports[report_type] = content

    def get_report(self, report_type: str) -> str:
        """获取分析报告。"""
        return self.reports.get(report_type, "")

    @property
    def market_report(self) -> str:
        """市场分析报告（便捷属性）。"""
        return self.reports.get("market", "")

    @market_report.setter
    def market_report(self, value: str) -> None:
        self.reports["market"] = value

    @property
    def sentiment_report(self) -> str:
        """情绪分析报告（便捷属性）。"""
        return self.reports.get("sentiment", "")

    @sentiment_report.setter
    def sentiment_report(self, value: str) -> None:
        self.reports["sentiment"] = value

    @property
    def news_report(self) -> str:
        """新闻分析报告（便捷属性）。"""
        return self.reports.get("news", "")

    @news_report.setter
    def news_report(self, value: str) -> None:
        self.reports["news"] = value

    @property
    def fundamentals_report(self) -> str:
        """基本面分析报告（便捷属性）。"""
        return self.reports.get("fundamentals", "")

    @fundamentals_report.setter
    def fundamentals_report(self, value: str) -> None:
        self.reports["fundamentals"] = value

    def system_prompt(self, base_prompt: str = "") -> str:
        """构建包含状态摘要的系统提示词（便捷方法）。

        等价于 build_system_prompt(base_prompt, self)。
        """
        return build_system_prompt(base_prompt, self)

    @property
    def completed_reports(self) -> List[str]:
        """已完成的报告类型列表。"""
        return [k for k, v in self.reports.items() if v]

    @property
    def pending_reports(self) -> List[str]:
        """未完成的报告类型列表。"""
        return [k for k in self.REPORT_LABELS if k not in self.completed_reports]

    @property
    def phase(self) -> str:
        """当前分析阶段。"""
        if self.final_decision:
            return "已完成"
        if self.risk_debate.count > 0:
            return "风险评估"
        if self.trader_plan:
            return "交易计划"
        if self.investment_plan:
            return "投资决策"
        if self.investment_debate.count > 0:
            return "投资辩论"
        if self.completed_reports:
            return "数据收集"
        return "初始化"

    def summary(self) -> str:
        """生成状态摘要，供 LLM 感知当前进度。"""
        lines = [
            "=== 当前分析状态 ===",
            f"公司: {self.company}",
            f"日期: {self.trade_date}",
            f"阶段: {self.phase}",
            "",
            "--- 报告进度 ---",
        ]

        for report_type, label in self.REPORT_LABELS.items():
            content = self.get_report(report_type)
            if content:
                lines.append(f"[x] {label}: 已完成 ({len(content)} 字)")
            else:
                lines.append(f"[ ] {label}: 待完成")

        if self.investment_debate.count > 0:
            lines.append(f"\n投资辩论: {self.investment_debate.count} 轮发言")
            if self.investment_debate.judge_decision:
                lines.append(f"裁决: {self.investment_debate.judge_decision[:100]}")

        if self.investment_plan:
            lines.append(f"投资计划: {len(self.investment_plan)} 字")

        if self.trader_plan:
            lines.append(f"交易计划: {len(self.trader_plan)} 字")

        if self.risk_debate.count > 0:
            lines.append(f"\n风险辩论: {self.risk_debate.count} 轮发言")
            if self.risk_debate.judge_decision:
                lines.append(f"裁决: {self.risk_debate.judge_decision[:100]}")

        if self.final_decision:
            lines.append(f"\n最终决策: {self.final_decision[:200]}")

        if self.todo_store.items:
            lines.append("")
            lines.append("--- 任务规划 ---")
            lines.append(self.todo_store.to_display())

        if self.task_store is not None:
            tasks = self.task_store.list()
            if tasks:
                lines.append("")
                lines.append("--- 任务系统 ---")
                status_icon = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}
                for t in tasks:
                    icon = status_icon.get(t.status, "[?]")
                    dep = f" (依赖: {', '.join(t.blocked_by)})" if t.blocked_by else ""
                    lines.append(f"  {icon} {t.id}: {t.subject}{dep}")

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """转为字典（兼容原 AgentState 格式）。"""
        return {
            "company_of_interest": self.company,
            "trade_date": self.trade_date,
            "market_report": self.reports.get("market", ""),
            "sentiment_report": self.reports.get("sentiment", ""),
            "news_report": self.reports.get("news", ""),
            "fundamentals_report": self.reports.get("fundamentals", ""),
            "investment_debate_state": {
                "history": self.investment_debate.history,
                "current_response": self.investment_debate.current_response,
                "count": self.investment_debate.count,
                "judge_decision": self.investment_debate.judge_decision,
            },
            "investment_plan": self.investment_plan,
            "trader_investment_plan": self.trader_plan,
            "risk_debate_state": {
                "history": self.risk_debate.history,
                "current_response": self.risk_debate.current_response,
                "count": self.risk_debate.count,
                "judge_decision": self.risk_debate.judge_decision,
            },
            "final_trade_decision": self.final_decision,
        }

    @classmethod
    def from_agent_state(cls, state_dict: Dict[str, Any]) -> "TradingContext":
        """从原 AgentState 字典创建 TradingContext（用于迁移过渡）。"""
        ctx = cls(
            company=state_dict.get("company_of_interest", ""),
            trade_date=state_dict.get("trade_date", ""),
        )
        for report_key in ["market", "sentiment", "news", "fundamentals"]:
            content = state_dict.get(f"{report_key}_report", "")
            if content:
                ctx.reports[report_key] = content

        invest_debate = state_dict.get("investment_debate_state", {})
        if invest_debate:
            ctx.investment_debate = DebateState(
                history=invest_debate.get("history", ""),
                current_response=invest_debate.get("current_response", ""),
                count=invest_debate.get("count", 0),
                judge_decision=invest_debate.get("judge_decision", ""),
            )

        ctx.investment_plan = state_dict.get("investment_plan", "")
        ctx.trader_plan = state_dict.get("trader_investment_plan", "")

        risk_debate = state_dict.get("risk_debate_state", {})
        if risk_debate:
            ctx.risk_debate = DebateState(
                history=risk_debate.get("history", ""),
                current_response=risk_debate.get("current_response", ""),
                count=risk_debate.get("count", 0),
                judge_decision=risk_debate.get("judge_decision", ""),
            )

        ctx.final_decision = state_dict.get("final_trade_decision", "")
        return ctx


# ============================================================
# System Prompt 注入
# ============================================================

CONTEXT_MARKER = "<!-- TRADING_CONTEXT -->"
MEMORY_MARKER = "<!-- MEMORY -->"
MAX_MEMORY_INJECT = 5


def _build_memory_section(context: TradingContext) -> str:
    """根据 context.company 匹配相关记忆，构建注入段。

    匹配规则：company（大写）出现在记忆的 name/description/tags 中。
    无匹配或无 memory_store 时返回空字符串。
    """
    store = context.memory_store
    if store is None:
        return ""

    company = context.company.upper()
    if not company:
        return ""

    try:
        index = store.list()
    except Exception as e:
        logger.warning(f"[memory] 读取记忆索引失败: {e}")
        return ""

    matched: List[str] = []
    for item in index:
        searchable = f"{item.name} {item.description} {' '.join(item.tags)}".upper()
        if company in searchable:
            content = store.load(item.name)
            if content:
                matched.append(
                    f"--- 记忆: {item.name} ---\n{content}"
                )
            if len(matched) >= MAX_MEMORY_INJECT:
                break

    if not matched:
        return ""

    lines = [
        MEMORY_MARKER,
        "=== 相关历史记忆 ===",
        f"以下记忆与当前分析标的 {context.company} 相关，请参考：",
        "",
    ]
    lines.extend(matched)
    return "\n".join(lines)


def build_system_prompt(
    base_prompt: str = "",
    context: Optional[TradingContext] = None,
) -> str:
    """构建包含状态摘要和记忆注入的系统提示词。

    将记忆注入 + TradingContext 摘要附加到基础 system prompt 尾部，
    确保 LLM 在每次调用时都能感知历史记忆和当前分析进度。

    Args:
        base_prompt: 基础系统提示词。
        context: 交易上下文（可选）。

    Returns:
        组合后的系统提示词。
    """
    parts = []

    if base_prompt:
        parts.append(base_prompt)

    if context:
        memory_section = _build_memory_section(context)
        if memory_section:
            parts.append("")
            parts.append(memory_section)

        parts.append("")
        parts.append(CONTEXT_MARKER)
        parts.append(context.summary())
        parts.append("")
        parts.append(_build_output_instructions())

    return "\n".join(parts)


def _build_output_instructions() -> str:
    """构建输出格式指引。"""
    return (
        "=== 输出格式指引 ===\n"
        "当你完成一项分析后，请用以下标记包裹报告内容，系统会自动提取：\n"
        f"[{REPORT_TAG}:<类型>] ... 报告内容 ... [/{REPORT_TAG}]\n"
        f"类型可选: market, sentiment, news, fundamentals, investment_plan, trader_plan, final_decision\n"
        "\n"
        "示例:\n"
        f"[{REPORT_TAG}:market]\n"
        "# 市场分析报告\n"
        "...\n"
        f"[/{REPORT_TAG}]\n"
    )


# ============================================================
# LLM 输出解析
# ============================================================

def parse_output(response: str, context: TradingContext) -> Dict[str, str]:
    """从 LLM 响应中提取报告/决策，写回 context。

    查找 [REPORT:type]...content...[/REPORT] 标记，
    提取内容并存入 context。

    Args:
        response: LLM 的文本响应。
        context: 交易上下文（会被原地修改）。

    Returns:
        本次提取到的 {report_type: content} 字典。
    """
    extracted = {}

    pattern = rf"\[{REPORT_TAG}:(\w+)\]\s*(.*?)\s*\[/{REPORT_TAG}\]"
    matches = re.findall(pattern, response, re.DOTALL)

    for report_type, content in matches:
        content = content.strip()
        if not content:
            continue

        if report_type in TradingContext.REPORT_LABELS:
            context.set_report(report_type, content)
            extracted[report_type] = content
            logger.info(f"[parse_output] 提取报告: {report_type} ({len(content)} 字)")

        elif report_type == "investment_plan":
            context.investment_plan = content
            extracted["investment_plan"] = content
            logger.info(f"[parse_output] 提取投资计划 ({len(content)} 字)")

        elif report_type == "trader_plan":
            context.trader_plan = content
            extracted["trader_plan"] = content
            logger.info(f"[parse_output] 提取交易计划 ({len(content)} 字)")

        elif report_type == "final_decision":
            context.final_decision = content
            extracted["final_decision"] = content
            logger.info(f"[parse_output] 提取最终决策 ({len(content)} 字)")

        else:
            logger.warning(f"[parse_output] 未知报告类型: {report_type}")

    if not extracted:
        logger.debug("[parse_output] 未检测到报告标记")

    return extracted


def strip_report_markers(text: str) -> str:
    """去除报告标记，返回纯净文本。"""
    pattern = rf"\[/?{REPORT_TAG}(:\w+)?\]"
    return re.sub(pattern, "", text).strip()


# ============================================================
# Context-Aware Loop 包装器
# ============================================================

DEFAULT_SYSTEM_PROMPT = (
    "你是一个专业的投资分析团队。你可以调用各种工具来获取股票数据、"
    "进行技术分析、情绪分析、新闻分析和基本面分析。\n"
    "\n"
    "📋 **工作流程：**\n"
    "1. 接到分析任务后，首先调用 todo_write 工具列出所有分析步骤，规划执行顺序\n"
    "2. 按顺序逐步执行每个分析任务（通过 task 工具调用对应的子 Agent）\n"
    "3. 每完成一步，更新 todo_write 中对应步骤的状态为 completed\n"
    "4. 所有分析完成后，综合各报告给出最终交易决策\n"
    "\n"
    "请在每个分析报告完成后用 REPORT 标记输出报告内容。\n"
    "最终请给出综合的交易决策。"
)


def context_aware_loop(
    llm: Any,
    company: str,
    trade_date: str,
    tool_registry: ToolRegistry,
    context: Optional[TradingContext] = None,
    base_system_prompt: str = "",
    config: Optional[AgentLoopConfig] = None,
    progress_callback: Any = None,
) -> AgentLoopResult:
    """带全局状态管理的 agent_loop 包装器。

    自动处理：
    1. 将 TradingContext 摘要注入 system prompt
    2. 执行 agent_loop
    3. 从最终响应中提取报告/决策写回 context

    Args:
        llm: LangChain ChatModel 实例。
        company: 目标公司/股票代码。
        trade_date: 交易日期。
        tool_registry: 已注册工具的 ToolRegistry。
        context: 交易上下文（None 则自动创建）。
        base_system_prompt: 基础系统提示词。
        config: agent_loop 配置。
        progress_callback: 进度回调。

    Returns:
        AgentLoopResult（context 会被原地更新）。
    """
    if context is None:
        context = TradingContext(company=company, trade_date=trade_date)

    base_prompt = base_system_prompt or DEFAULT_SYSTEM_PROMPT
    system_prompt = build_system_prompt(base_prompt, context)

    messages: List[BaseMessage] = [
        HumanMessage(content=f"请对股票 {company} 进行全面分析，交易日期为 {trade_date}。"),
    ]

    result = agent_loop(
        llm=llm,
        messages=messages,
        tool_registry=tool_registry,
        system_prompt=system_prompt,
        config=config,
        progress_callback=progress_callback,
    )

    if result.final_response:
        parse_output(result.final_response, context)

    if context.memory_store is not None:
        try:
            from tradingcc.memory.extractor import MemoryExtractor

            extractor = MemoryExtractor(llm, context, context.memory_store)
            extracted = extractor.extract(result.messages)
            if extracted:
                logger.info(
                    f"[context_aware_loop] 提取 {len(extracted)} 条记忆"
                )
        except Exception as e:
            logger.warning(f"[context_aware_loop] 记忆提取失败: {e}")

    result.extra = {"context": context}

    return result
