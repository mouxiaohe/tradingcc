"""核心类型定义。

定义 agent_loop 中使用的基础数据结构。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ToolResult:
    """工具执行结果。

    Attributes:
        output: 工具输出的文本内容。
        error: 如果执行失败，错误信息。
        tool_use_id: 对应的 tool_use 请求 ID（用于 ToolMessage 关联）。
    """

    output: str = ""
    error: Optional[str] = None
    tool_use_id: str = ""

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def to_content(self) -> str:
        """转为可注入消息的内容字符串。"""
        if self.is_error:
            return f"工具执行错误: {self.error}"
        return self.output
