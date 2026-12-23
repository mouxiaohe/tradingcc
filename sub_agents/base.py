"""子 Agent 基础设施。

提供子 Agent 的抽象基类、配置和注册中心。
子 Agent 拥有独立的 system prompt 和工具集，运行自己的 agent_loop 实例。
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from langchain_core.messages import BaseMessage, HumanMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.agent_loop.loop import AgentLoopConfig, agent_loop
from tradingcc.agent_loop.tool import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class SubAgentConfig:
    """子 Agent 配置。

    Attributes:
        name: 子 Agent 唯一标识（如 "market_analyst"）。
        description: 功能描述，供 TaskTool 向主 Agent 展示。
        system_prompt_template: 系统提示词模板（可包含 {变量}）。
        tool_names: 从全量金融工具中筛选的工具名称列表。
        max_iterations: 子 Agent 循环上限（默认 20，低于主 Agent）。
    """

    name: str
    description: str
    system_prompt_template: str
    tool_names: List[str]
    max_iterations: int = 20


class SubAgent(ABC):
    """子 Agent 抽象基类。

    子类需实现 build_system_prompt()，根据任务描述生成完整的系统提示词。
    """

    def __init__(
        self,
        config: SubAgentConfig,
        llm: Any,
        context: TradingContext,
    ) -> None:
        self.config = config
        self.llm = llm
        self.context = context

    @abstractmethod
    def build_system_prompt(self, task_description: str) -> str:
        """根据任务描述构建完整的系统提示词。

        Args:
            task_description: 主 Agent 传入的任务描述。

        Returns:
            填充完模板变量的系统提示词。
        """
        ...

    def create_tool_registry(self) -> ToolRegistry:
        """从全量金融工具中按 config.tool_names 筛选，构建子 Agent 专用 registry。"""
        from tradingcc.tools.financial_tools import (
            _build_unified_tools,
            _build_us_market_tools,
            _build_news_tools,
            _build_china_market_tools,
        )

        all_builders = [
            _build_unified_tools,
            _build_us_market_tools,
            _build_news_tools,
            _build_china_market_tools,
        ]

        registry = ToolRegistry()
        needed = set(self.config.tool_names)

        for builder in all_builders:
            try:
                for tool in builder():
                    if tool.name in needed:
                        registry.register(tool)
                        needed.discard(tool.name)
            except Exception as e:
                logger.warning(f"[SubAgent:{self.config.name}] 工具构建失败: {e}")

        if needed:
            logger.warning(f"[SubAgent:{self.config.name}] 未找到工具: {needed}")

        logger.info(
            f"[SubAgent:{self.config.name}] 注册 {len(registry)}/{len(self.config.tool_names)} 个工具"
        )
        return registry

    def run(self, task_description: str) -> str:
        """执行子 Agent loop，返回最终报告文本。

        Args:
            task_description: 任务描述（通常包含股票代码、日期等）。

        Returns:
            子 Agent 生成的报告文本。
        """
        logger.info(f"[SubAgent:{self.config.name}] 开始执行任务: {task_description[:100]}...")

        system_prompt = self.build_system_prompt(task_description)
        tool_registry = self.create_tool_registry()

        config = AgentLoopConfig(max_iterations=self.config.max_iterations)
        messages: List[BaseMessage] = [HumanMessage(content=task_description)]

        result = agent_loop(
            llm=self.llm,
            messages=messages,
            tool_registry=tool_registry,
            system_prompt=system_prompt,
            config=config,
        )

        logger.info(
            f"[SubAgent:{self.config.name}] 完成: {result.iterations} 轮, "
            f"{result.tool_calls_count} 次工具调用, 报告长度 {len(result.final_response)}"
        )
        return result.final_response


class SubAgentRegistry:
    """子 Agent 注册中心。

    管理所有可用的子 Agent 类型，供 TaskTool 查询和调用。
    """

    def __init__(self) -> None:
        self._agents: Dict[str, SubAgent] = {}

    def register(self, agent: SubAgent) -> None:
        """注册子 Agent 实例。"""
        self._agents[agent.config.name] = agent
        logger.info(f"[SubAgentRegistry] 注册: {agent.config.name}")

    def get(self, name: str) -> Optional[SubAgent]:
        """获取子 Agent 实例。"""
        return self._agents.get(name)

    def list_agents(self) -> List[Dict[str, str]]:
        """列出所有已注册的子 Agent（名称 + 描述）。"""
        return [
            {"name": agent.config.name, "description": agent.config.description}
            for agent in self._agents.values()
        ]

    def __contains__(self, name: str) -> bool:
        return name in self._agents

    def __len__(self) -> int:
        return len(self._agents)
