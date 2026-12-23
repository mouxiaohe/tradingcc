"""L2 旧工具结果摘要压缩。

将早期冗长的 ToolMessage 内容替换为短占位符，
仅保留最近 N 条完整内容。纯规则压缩，不调用 LLM。
"""

from __future__ import annotations

import logging
from typing import List

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

DEFAULT_KEEP_RECENT = 3
PLACEHOLDER_TEMPLATE = '<old-tool-result summary="[已压缩]" tool_name="{tool_name}"/>'


def compress_tools(
    messages: List[BaseMessage],
    keep_recent: int = DEFAULT_KEEP_RECENT,
) -> List[BaseMessage]:
    """压缩早期 ToolMessage 内容为占位符。

    保留最近 keep_recent 条 ToolMessage 的完整内容，
    更早的替换为短占位符，保留 tool_call_id 和 tool_name。

    Args:
        messages: 消息列表。
        keep_recent: 保留完整内容的最近 ToolMessage 数量。

    Returns:
        压缩后的新消息列表（不修改原列表）。
    """
    tool_indices: List[int] = []
    for i, msg in enumerate(messages):
        if isinstance(msg, ToolMessage):
            tool_indices.append(i)

    if len(tool_indices) <= keep_recent:
        return list(messages)

    compress_count = len(tool_indices) - keep_recent
    indices_to_compress = set(tool_indices[:compress_count])

    result: List[BaseMessage] = []
    for i, msg in enumerate(messages):
        if i in indices_to_compress and isinstance(msg, ToolMessage):
            tool_name = _find_tool_name(messages, msg.tool_call_id)
            placeholder = PLACEHOLDER_TEMPLATE.format(tool_name=tool_name)
            compressed = ToolMessage(
                content=placeholder,
                tool_call_id=msg.tool_call_id,
            )
            result.append(compressed)
        else:
            result.append(msg)

    compressed_count = len(indices_to_compress)
    logger.info(
        f"[compressor] 压缩 {compressed_count} 条旧 ToolMessage, "
        f"保留最近 {keep_recent} 条完整"
    )
    return result


def _find_tool_name(messages: List[BaseMessage], tool_call_id: str) -> str:
    """从消息列表中查找与 tool_call_id 对应的 tool_name。"""
    for msg in messages:
        if isinstance(msg, AIMessage):
            for tc in getattr(msg, "tool_calls", []):
                if tc.get("id") == tool_call_id:
                    return tc.get("name", "unknown")
    return "unknown"
