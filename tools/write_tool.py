"""Write 工具：写入/创建文件。"""

from __future__ import annotations

import os
import logging
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool

logger = logging.getLogger(__name__)


class WriteTool(Tool):
    """将内容写入指定文件。

    如果文件不存在则创建，存在则覆盖。
    自动创建不存在的父目录。
    """

    @property
    def name(self) -> str:
        return "write"

    @property
    def description(self) -> str:
        return (
            "将指定内容写入文件。如果文件不存在则创建，存在则完全覆盖。"
            "自动创建不存在的父目录。"
            "注意：这是覆盖写入，如需修改部分内容请使用 edit 工具。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "要写入的文件绝对路径。",
                },
                "content": {
                    "type": "string",
                    "description": "要写入的完整文件内容。",
                },
            },
            "required": ["file_path", "content"],
        }

    def execute(self, file_path: str, content: str) -> str:
        """写入文件。

        Args:
            file_path: 文件路径。
            content: 文件内容。

        Returns:
            操作结果信息。
        """
        if not file_path:
            return "错误: file_path 不能为空"

        logger.info(f"[Write] 写入文件: {file_path}, 内容长度: {len(content)}")

        try:
            # 确保父目录存在
            parent_dir = os.path.dirname(file_path)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)

            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)

            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
            return f"成功写入文件: {file_path} ({len(content)} 字符, {line_count} 行)"

        except PermissionError:
            return f"错误: 无权限写入文件: {file_path}"
        except Exception as e:
            return f"错误: 写入文件失败: {e}"
