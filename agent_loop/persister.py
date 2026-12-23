"""L3 大结果落盘。

将超过阈值的 ToolMessage 内容写入磁盘，
上下文中仅保留预览 + 文件引用，零 Token 开销。
模型可通过 read 工具重新读取完整内容。
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

DEFAULT_THRESHOLD = 200_000
DEFAULT_OUTPUT_DIR = ".task_outputs/tool-results"
MANIFEST_FILE = ".task_outputs/MANIFEST.json"
PREVIEW_LENGTH = 200

PLACEHOLDER_TEMPLATE = (
    '<persisted-output file="{file}" tool="{tool_name}" '
    'size="{size}" preview="{preview}"/>'
)


def persist_large_results(
    messages: List[BaseMessage],
    threshold: int = DEFAULT_THRESHOLD,
    output_dir: str = DEFAULT_OUTPUT_DIR,
) -> List[BaseMessage]:
    """将超过阈值的 ToolMessage 内容落盘，替换为文件引用。

    Args:
        messages: 消息列表。
        threshold: 内容长度阈值（字节），超过则落盘。
        output_dir: 落盘目录。

    Returns:
        替换后的新消息列表（不修改原列表）。
    """
    result: List[BaseMessage] = []
    persisted_count = 0

    for msg in messages:
        if not isinstance(msg, ToolMessage):
            result.append(msg)
            continue

        if len(msg.content) <= threshold:
            result.append(msg)
            continue

        tool_name = _find_tool_name(messages, msg.tool_call_id)
        file_path = _persist_content(
            tool_call_id=msg.tool_call_id,
            tool_name=tool_name,
            content=msg.content,
            output_dir=output_dir,
        )

        original_size = len(msg.content)
        preview = msg.content[:PREVIEW_LENGTH].replace("\n", " ").replace('"', '\\"')
        size_str = _format_size(original_size)

        placeholder = PLACEHOLDER_TEMPLATE.format(
            file=file_path,
            tool_name=tool_name,
            size=size_str,
            preview=preview,
        )

        result.append(ToolMessage(
            content=placeholder,
            tool_call_id=msg.tool_call_id,
        ))
        persisted_count += 1

    if persisted_count > 0:
        logger.info(
            f"[persister] 落盘 {persisted_count} 条大结果 "
            f"(阈值 {threshold} 字节) → {output_dir}/"
        )

    return result


def _persist_content(
    tool_call_id: str,
    tool_name: str,
    content: str,
    output_dir: str,
) -> str:
    """将内容写入 JSON 文件并更新 MANIFEST。

    Returns:
        文件的相对路径。
    """
    os.makedirs(output_dir, exist_ok=True)

    filename = f"{tool_call_id}.json"
    file_path = os.path.join(output_dir, filename)

    payload: Dict[str, Any] = {
        "tool_call_id": tool_call_id,
        "tool_name": tool_name,
        "original_size": len(content),
        "persisted_at": datetime.now().isoformat(),
        "content": content,
    }

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    _update_manifest(
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        file_path=file_path,
        original_size=len(content),
        preview=content[:PREVIEW_LENGTH],
    )

    return file_path


def _update_manifest(
    tool_call_id: str,
    tool_name: str,
    file_path: str,
    original_size: int,
    preview: str,
) -> None:
    """更新 MANIFEST.json 索引文件。"""
    manifest_path = MANIFEST_FILE
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)

    manifest: List[Dict[str, Any]] = []
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except (json.JSONDecodeError, OSError):
            manifest = []

    manifest.append({
        "tool_call_id": tool_call_id,
        "tool_name": tool_name,
        "file": file_path,
        "original_size": original_size,
        "preview": preview,
        "persisted_at": datetime.now().isoformat(),
    })

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def _find_tool_name(messages: List[BaseMessage], tool_call_id: str) -> str:
    """从消息列表中查找与 tool_call_id 对应的 tool_name。"""
    for msg in messages:
        if isinstance(msg, AIMessage):
            for tc in getattr(msg, "tool_calls", []):
                if tc.get("id") == tool_call_id:
                    return tc.get("name", "unknown")
    return "unknown"


def _format_size(size_bytes: int) -> str:
    """格式化字节数为可读字符串。"""
    if size_bytes < 1024:
        return f"{size_bytes}B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f}KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f}MB"
