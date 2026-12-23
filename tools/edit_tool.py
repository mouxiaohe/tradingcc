"""Edit 工具：精确编辑文件内容（查找替换）。"""

from __future__ import annotations

import os
import logging
from typing import Any, Dict

from tradingcc.agent_loop.tool import Tool

logger = logging.getLogger(__name__)


class EditTool(Tool):
    """通过精确匹配进行文件编辑（查找替换）。

    在文件中查找 old_string 并替换为 new_string。
    要求 old_string 在文件中唯一出现，否则拒绝执行。
    """

    @property
    def name(self) -> str:
        return "edit"

    @property
    def description(self) -> str:
        return (
            "对文件进行精确的查找替换编辑。"
            "提供 old_string（要被替换的原文）和 new_string（替换后的新内容）。"
            "要求 old_string 在文件中必须唯一出现（仅匹配一处），"
            "如果匹配多处或零处都会拒绝执行。"
            "建议 old_string 包含足够的上下文（前后各 2-3 行）以确保唯一性。"
        )

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "要编辑的文件绝对路径。",
                },
                "old_string": {
                    "type": "string",
                    "description": "要被替换的原始文本（必须在文件中唯一出现）。",
                },
                "new_string": {
                    "type": "string",
                    "description": "替换后的新文本。",
                },
            },
            "required": ["file_path", "old_string", "new_string"],
        }

    def execute(self, file_path: str, old_string: str, new_string: str) -> str:
        """编辑文件。

        Args:
            file_path: 文件路径。
            old_string: 要被替换的原文。
            new_string: 替换后的新文。

        Returns:
            操作结果信息。
        """
        if not os.path.exists(file_path):
            return f"错误: 文件不存在: {file_path}"

        if not old_string:
            return "错误: old_string 不能为空"

        logger.info(f"[Edit] 编辑文件: {file_path}")

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            # 检查 old_string 出现次数
            count = content.count(old_string)

            if count == 0:
                return (
                    f"错误: old_string 在文件中未找到。\n"
                    f"请确认文本内容与实际文件匹配（注意空格和缩进）。"
                )

            if count > 1:
                return (
                    f"错误: old_string 在文件中出现 {count} 次，必须唯一。\n"
                    f"请增加上下文（包含更多前后行）以确保唯一匹配。"
                )

            # 执行替换
            new_content = content.replace(old_string, new_string, 1)

            with open(file_path, "w", encoding="utf-8") as f:
                f.write(new_content)

            # 生成 diff 预览
            old_lines = old_string.split("\n")
            new_lines = new_string.split("\n")
            diff_preview = _generate_diff_preview(old_lines, new_lines, file_path)

            return f"成功编辑文件: {file_path}\n{diff_preview}"

        except PermissionError:
            return f"错误: 无权限编辑文件: {file_path}"
        except Exception as e:
            return f"错误: 编辑文件失败: {e}"


def _generate_diff_preview(old_lines: list, new_lines: list, file_path: str) -> str:
    """生成简洁的 diff 预览。"""
    parts = [f"--- {file_path} (原始)", f"+++ {file_path} (修改后)"]

    max_show = 10
    shown = 0

    for line in old_lines[:max_show]:
        parts.append(f"- {line}")
        shown += 1
    if len(old_lines) > max_show:
        parts.append(f"- ... (省略 {len(old_lines) - max_show} 行)")

    shown = 0
    for line in new_lines[:max_show]:
        parts.append(f"+ {line}")
        shown += 1
    if len(new_lines) > max_show:
        parts.append(f"+ ... (省略 {len(new_lines) - max_show} 行)")

    return "\n".join(parts)
