"""Task 工具：主 Agent 通过此工具调用子 Agent。

主 Agent 在 agent_loop 中可调用 task 工具，指定子 Agent 类型和任务描述，
子 Agent 将独立运行自己的 agent_loop 并返回结果。
报告会自动写入 TradingContext.reports。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from tradingcc.agent_loop.tool import Tool
from tradingcc.sub_agents.base import SubAgentRegistry

logger = logging.getLogger(__name__)

# 子 Agent 类型 → 报告类型映射
AGENT_TO_REPORT_TYPE = {
    "market_analyst": "market",
    "sentiment_analyst": "sentiment",
    "news_analyst": "news",
    "fundamentals_analyst": "fundamentals",
}


class TaskTool(Tool):
    """启动专业子 Agent 执行分析任务。

    当需要特定领域的专业分析时（如技术分析、情绪分析等），
    调用此工具启动对应的子 Agent。子 Agent 拥有独立的系统提示词和专用工具集，
    会独立完成分析任务并返回报告。
    报告会自动保存到 TradingContext.reports 中。
    """

    def __init__(
        self,
        registry: SubAgentRegistry,
        context: Optional[Any] = None,
    ) -> None:
        self._registry = registry
        self._context = context

    @property
    def name(self) -> str:
        return "task"

    @property
    def description(self) -> str:
        agents = self._registry.list_agents()
        agent_list = "、".join(f"{a['name']}({a['description']})" for a in agents)
        return (
            "启动专业子 Agent 执行分析任务。"
            "子 Agent 拥有独立的系统提示词和专用工具集，会独立完成分析任务并返回报告。"
            f"当前可用的子 Agent: {agent_list}"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        agent_names = [a["name"] for a in self._registry.list_agents()]
        return {
            "type": "object",
            "properties": {
                "agent_type": {
                    "type": "string",
                    "description": "子 Agent 类型标识",
                    "enum": agent_names,
                },
                "task_description": {
                    "type": "string",
                    "description": (
                        "任务描述，应包含股票代码、分析日期等关键信息。"
                        "子 Agent 将根据此描述独立执行分析。"
                    ),
                },
            },
            "required": ["agent_type", "task_description"],
        }

    def execute(self, agent_type: str, task_description: str) -> str:
        """执行子 Agent 任务，并自动保存报告到 context。

        Args:
            agent_type: 子 Agent 类型（如 "market_analyst"）。
            task_description: 任务描述。

        Returns:
            子 Agent 生成的报告文本。
        """
        agent = self._registry.get(agent_type)
        if agent is None:
            available = [a["name"] for a in self._registry.list_agents()]
            return f"错误: 未知的子 Agent 类型 '{agent_type}'，可用类型: {available}"

        logger.info(f"[TaskTool] 启动子 Agent '{agent_type}': {task_description[:80]}...")

        try:
            result = agent.run(task_description)
            logger.info(f"[TaskTool] 子 Agent '{agent_type}' 完成, 报告长度: {len(result)}")

            # 自动保存报告到 TradingContext
            report_type = AGENT_TO_REPORT_TYPE.get(agent_type)
            if report_type and self._context and result:
                self._context.set_report(report_type, result)
                logger.info(f"[TaskTool] 报告已保存到 context.reports['{report_type}'] ({len(result)} 字)")

            return result
        except Exception as e:
            logger.error(f"[TaskTool] 子 Agent '{agent_type}' 执行失败: {e}")
            return f"错误: 子 Agent '{agent_type}' 执行失败: {e}"
