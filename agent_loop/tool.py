"""Tool 基类和注册表。

所有工具（Bash/Read/金融数据等）都实现 Tool 接口，
通过 ToolRegistry 统一管理，供 agent_loop 调用。
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional

from tradingcc.agent_loop.types import ToolResult

logger = logging.getLogger(__name__)


class Tool(ABC):
    """工具基类。

    所有工具必须实现 name, description, parameters_schema 和 execute。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """工具唯一标识名（如 "get_stock_market_data"）。"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述，供 LLM 理解工具用途。"""
        ...

    @property
    @abstractmethod
    def parameters_schema(self) -> Dict[str, Any]:
        """参数的 JSON Schema，描述工具接受的参数结构。

        示例:
            {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "股票代码"},
                    "date": {"type": "string", "description": "日期 YYYY-MM-DD"}
                },
                "required": ["ticker", "date"]
            }
        """
        ...

    @abstractmethod
    def execute(self, **kwargs: Any) -> str:
        """执行工具逻辑。

        Args:
            **kwargs: 工具参数（由 LLM 的 tool_calls 提供）。

        Returns:
            工具输出字符串。

        Raises:
            Exception: 工具执行失败时抛出异常。
        """
        ...

    def to_langchain_tool(self) -> Dict[str, Any]:
        """转换为 LangChain 格式的工具定义（用于 bind_tools）。

        Returns:
            {"name": ..., "description": ..., "parameters": ...} 字典。
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters_schema,
        }

    def run_safe(self, **kwargs: Any) -> ToolResult:
        """安全执行工具，捕获异常。

        Returns:
            ToolResult，成功时 output 有值，失败时 error 有值。
        """
        try:
            output = self.execute(**kwargs)
            return ToolResult(output=str(output))
        except Exception as e:
            logger.error(f"工具 '{self.name}' 执行失败: {e}", exc_info=True)
            return ToolResult(error=str(e))


class ToolRegistry:
    """工具注册表，管理所有可用工具。"""

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """注册一个工具。

        Raises:
            ValueError: 同名工具已注册。
        """
        if tool.name in self._tools:
            raise ValueError(f"工具 '{tool.name}' 已注册")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        """按名称获取工具。"""
        return self._tools.get(name)

    def get_or_raise(self, name: str) -> Tool:
        """按名称获取工具，未找到时抛出异常。"""
        tool = self.get(name)
        if tool is None:
            available = ", ".join(self._tools.keys()) or "(无)"
            raise KeyError(f"工具 '{name}' 未注册。可用: {available}")
        return tool

    def list_tools(self) -> List[str]:
        """列出所有已注册工具名称。"""
        return list(self._tools.keys())

    def list_schemas(self) -> List[Dict[str, Any]]:
        """列出所有工具的 LangChain 格式定义，供 bind_tools 使用。"""
        return [tool.to_langchain_tool() for tool in self._tools.values()]

    def execute(self, name: str, **kwargs: Any) -> ToolResult:
        """按名称执行工具。

        Args:
            name: 工具名称。
            **kwargs: 工具参数。

        Returns:
            ToolResult。
        """
        tool = self.get(name)
        if tool is None:
            return ToolResult(error=f"工具 '{name}' 未注册")
        return tool.run_safe(**kwargs)

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools


class FunctionTool(Tool):
    """基于函数快速创建工具的便捷类。

    用法:
        tool = FunctionTool(
            name="get_weather",
            description="获取天气",
            parameters_schema={...},
            fn=lambda city: f"{city}的天气是晴天",
        )
    """

    def __init__(
        self,
        name: str,
        description: str,
        parameters_schema: Dict[str, Any],
        fn: Callable[..., str],
    ) -> None:
        self._name = name
        self._description = description
        self._schema = parameters_schema
        self._fn = fn

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return self._schema

    def execute(self, **kwargs: Any) -> str:
        return self._fn(**kwargs)
