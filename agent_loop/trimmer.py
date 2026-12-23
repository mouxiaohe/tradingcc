"""L1 消息裁剪器 + 计划保护。

当消息数超过阈值时裁剪中间消息，
保证 tool_call 配对完整性和 todo_write 计划始终在上下文中。
"""

from __future__ import annotations

import logging
from typing import List, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_MESSAGES = 50
HEAD_SIZE = 3
TODO_WRITE_TOOL = "todo_write"


def trim_messages(
    messages: List[BaseMessage],
    max_messages: int = DEFAULT_MAX_MESSAGES,
) -> List[BaseMessage]:
    """裁剪消息列表，保留头部 + 尾部，确保配对完整和计划保护。

    Args:
        messages: 完整消息列表。
        max_messages: 最大消息数阈值。

    Returns:
        裁剪后的消息列表（≤ max_messages）。
    """
    if len(messages) <= max_messages:
        return list(messages)

    all_units = _group_into_units(messages)
    if not all_units:
        return list(messages)

    head_units: List[List[BaseMessage]] = []
    head_count = 0
    for unit in all_units:
        head_units.append(unit)
        head_count += len(unit)
        if head_count >= HEAD_SIZE:
            break

    remaining_units = all_units[len(head_units):]
    if not remaining_units:
        result: List[BaseMessage] = []
        for u in head_units:
            result.extend(u)
        return result[:max_messages]

    tail_budget = max_messages - head_count
    if tail_budget <= 0:
        result = []
        for u in head_units:
            result.extend(u)
        return result[:max_messages]

    total_remaining = sum(len(u) for u in remaining_units)
    if total_remaining <= tail_budget:
        result = []
        for u in head_units:
            result.extend(u)
        for u in remaining_units:
            result.extend(u)
        return _apply_plan_protection(result, [], max_messages)

    discard_count = 0
    start_idx = 0
    for i, unit in enumerate(remaining_units):
        remaining_total = total_remaining - discard_count
        if remaining_total <= tail_budget:
            start_idx = i
            break
        discard_count += len(unit)
        start_idx = i + 1

    kept_units = remaining_units[start_idx:]
    discarded_msgs: List[BaseMessage] = []
    for u in remaining_units[:start_idx]:
        discarded_msgs.extend(u)

    result = []
    for u in head_units:
        result.extend(u)
    for u in kept_units:
        result.extend(u)

    if len(result) > max_messages and kept_units:
        head_size = sum(len(u) for u in head_units)
        while len(result) > max_messages and len(kept_units) > 0:
            removed = kept_units.pop(0)
            for _ in removed:
                result.pop(head_size)
            discarded_msgs.extend(removed)

    result = _apply_plan_protection(result, discarded_msgs, max_messages)

    logger.info(
        f"[trimmer] 裁剪: {len(messages)} -> {len(result)} 条消息, "
        f"丢弃 {len(discarded_msgs)} 条"
    )
    return result


def _group_into_units(messages: List[BaseMessage]) -> List[List[BaseMessage]]:
    """将消息按轮次分组为不可拆分的单元。

    规则：
    - 普通消息 → 独立单元
    - AIMessage（无 tool_calls）→ 独立单元
    - AIMessage（有 tool_calls）+ 后续 ToolMessage → 合并为一个单元
    """
    units: List[List[BaseMessage]] = []
    i = 0

    while i < len(messages):
        msg = messages[i]

        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            unit = [msg]
            j = i + 1
            tool_call_ids = {tc.get("id") for tc in msg.tool_calls}
            while j < len(messages) and isinstance(messages[j], ToolMessage):
                unit.append(messages[j])
                if messages[j].tool_call_id in tool_call_ids:
                    tool_call_ids.discard(messages[j].tool_call_id)
                if not tool_call_ids:
                    j += 1
                    break
                j += 1
            units.append(unit)
            i = j
        else:
            units.append([msg])
            i += 1

    return units


def _is_todo_write_msg(msg: BaseMessage) -> bool:
    """检查消息是否是 todo_write 调用的一部分。"""
    if isinstance(msg, AIMessage):
        for tc in getattr(msg, "tool_calls", []):
            if tc.get("name") == TODO_WRITE_TOOL:
                return True
    return False


def _has_todo_write(messages: List[BaseMessage]) -> bool:
    """检查消息列表中是否包含 todo_write 调用。"""
    return any(_is_todo_write_msg(m) for m in messages)


def _find_todo_write_pair(
    messages: List[BaseMessage],
) -> Optional[List[BaseMessage]]:
    """从消息列表尾部反向查找最近的 todo_write 调用对。

    Returns:
        包含 AIMessage(tool_calls) + ToolMessage 的单元，未找到返回 None。
    """
    for i in range(len(messages) - 1, -1, -1):
        msg = messages[i]
        if _is_todo_write_msg(msg):
            pair = [msg]
            for k in range(i + 1, len(messages)):
                if isinstance(messages[k], ToolMessage):
                    pair.append(messages[k])
                else:
                    break
            return pair
    return None


def _apply_plan_protection(
    result: List[BaseMessage],
    discarded: List[BaseMessage],
    max_messages: int,
) -> List[BaseMessage]:
    """确保裁剪结果中包含最新的 todo_write 调用对。

    若裁剪结果中不存在 todo_write ToolMessage，
    从 discarded 中找回最近的一对，替换尾部普通消息。
    """
    has_todo_write = _has_todo_write(result)
    if has_todo_write:
        return result

    pair = _find_todo_write_pair(discarded)
    logger.debug(f"[trimmer] plan protection: discarded={len(discarded)} msgs, pair found={pair is not None}")
    if pair is None:
        return result

    pair_size = len(pair)
    result = result + pair
    logger.info(f"[trimmer] 计划保护: 追加 todo_write 对 ({pair_size} 条), 总计 {len(result)} 条")
    return result
