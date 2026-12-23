"""Read 工具：读取文件内容。"""

from __future__ import annotations

import os
import logging
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool

logger = logging.getLogger(__name__)


class ReadTool(Tool):
    """读取文件内容，支持按行范围读取。

    可读取文本文件和图片文件（图片会返回 base64 描述）。
    大文件会自动截断并提示使用 offset/limit 分段读取。
    """

    @property
    def name(self) -> str:
        return "read"

    @property
    def description(self) -> str:
        return (
            "读取指定文件的内容并返回。支持文本文件。"
            "可通过 offset 和 limit 参数分段读取大文件。"
            "返回内容包含行号前缀（如 '  1\\t第一行内容'），方便定位。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "要读取的文件绝对路径。",
                },
                "offset": {
                    "type": "integer",
                    "description": "起始行号（从 1 开始），默认 1。",
                    "default": 1,
                },
                "limit": {
                    "type": "integer",
                    "description": "最多读取的行数，默认 2000。",
                    "default": 2000,
                },
            },
            "required": ["file_path"],
        }

    def execute(self, file_path: str, offset: int = 1, limit: int = 2000) -> str:
        """读取文件内容。

        Args:
            file_path: 文件路径。
            offset: 起始行号（从 1 开始）。
            limit: 最大读取行数。

        Returns:
            带行号的文件内容。
        """
        if not os.path.exists(file_path):
            return f"错误: 文件不存在: {file_path}"

        if os.path.isdir(file_path):
            return f"错误: 路径是目录而非文件: {file_path}"

        offset = max(offset, 1)
        limit = max(limit, 1)

        logger.info(f"[Read] 读取文件: {file_path}, offset={offset}, limit={limit}")

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            total_lines = len(lines)

            # 计算实际读取范围
            start_idx = offset - 1  # 转为 0-indexed
            end_idx = min(start_idx + limit, total_lines)

            if start_idx >= total_lines:
                return f"文件共 {total_lines} 行，offset={offset} 已超出范围"

            selected_lines = lines[start_idx:end_idx]

            # 计算行号宽度，用于对齐
            line_num_width = len(str(end_idx))

            output_parts = []
            for i, line in enumerate(selected_lines):
                line_num = start_idx + i + 1
                # 去掉行尾换行符，避免双换行
                line_content = line.rstrip("\n\r")
                output_parts.append(f"{line_num:>{line_num_width}}\t{line_content}")

            result = "\n".join(output_parts)

            # 添加文件信息头
            header = f"[文件: {file_path}, 共 {total_lines} 行"
            if total_lines > limit:
                header += f", 显示第 {offset}-{end_idx} 行"
            header += "]\n"

            return header + result

        except PermissionError:
            return f"错误: 无权限读取文件: {file_path}"
        except Exception as e:
            return f"错误: 读取文件失败: {e}"
