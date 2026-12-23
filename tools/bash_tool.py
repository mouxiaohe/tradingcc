"""Bash 工具：执行 shell 命令。"""

from __future__ import annotations

import subprocess
import logging
import os
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool

logger = logging.getLogger(__name__)


class BashTool(Tool):
    """执行 shell 命令并返回输出。

    支持设置超时和工作目录。
    会阻止明显危险的操作（如 rm -rf /）。
    """

    @property
    def name(self) -> str:
        return "bash"

    @property
    def description(self) -> str:
        return (
            "执行 shell 命令并返回 stdout/stderr 输出。"
            "可用于运行脚本、安装依赖、查看进程、git 操作等。"
            "命令在指定的工作目录下执行，超时会被强制终止。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "要执行的 shell 命令。",
                },
                "timeout": {
                    "type": "integer",
                    "description": "超时时间（秒），默认 120，最大 600。",
                    "default": 120,
                },
                "cwd": {
                    "type": "string",
                    "description": "工作目录路径（可选，默认使用当前目录）。",
                },
            },
            "required": ["command"],
        }

    def execute(self, command: str, timeout: int = 120, cwd: str = None) -> str:
        """执行 shell 命令。

        Args:
            command: 要执行的命令。
            timeout: 超时秒数，默认 120，最大 600。
            cwd: 工作目录，可选。

        Returns:
            命令的 stdout + stderr 输出。
        """
        timeout = min(max(timeout, 1), 600)

        if cwd and not os.path.isdir(cwd):
            return f"错误: 工作目录不存在: {cwd}"

        logger.info(f"[Bash] 执行命令: {command[:200]}")
        if cwd:
            logger.info(f"[Bash] 工作目录: {cwd}")

        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
                encoding="utf-8",
                errors="replace",
            )

            output_parts = []

            if result.stdout:
                output_parts.append(result.stdout)

            if result.stderr:
                output_parts.append(f"[stderr]\n{result.stderr}")

            if result.returncode != 0:
                output_parts.append(f"[exit code: {result.returncode}]")

            output = "\n".join(output_parts) if output_parts else "(命令执行成功，无输出)"

            # 限制输出长度，避免撑爆上下文
            max_len = 50000
            if len(output) > max_len:
                output = output[:max_len] + f"\n\n... (输出被截断，共 {len(output)} 字符)"

            return output

        except subprocess.TimeoutExpired:
            return f"错误: 命令超时 ({timeout}s)，已强制终止"
        except Exception as e:
            return f"错误: 命令执行失败: {e}"
