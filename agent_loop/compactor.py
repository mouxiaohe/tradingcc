"""L4 全量摘要 + Session Memory 优先。

当消息数超过阈值时，用结构化摘要替换早期消息，
优先使用 Session Memory（零 API 调用），回退至 LLM 生成摘要。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, List, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

DEFAULT_TRIGGER_COUNT = 80
DEFAULT_KEEP_RECENT = 5
DEFAULT_CONTEXT_WINDOW = 64000

MESSAGE_OVERHEAD_TOKENS = 4
CHARS_PER_TOKEN = 4

COMPACT_SYSTEM_PROMPT_TEMPLATE = """=== 会话历史摘要 ===

{summary}

=== 以上是之前对话的摘要，以下是最近的对话 ==="""

LLM_SUMMARY_PROMPT = """请对以下对话历史生成结构化摘要。要求：

1. **当前目标**：用户的主要分析任务是什么
2. **已完成工作**：已获取的关键数据、完成的分析步骤
3. **关键发现**：重要的数据点或结论
4. **待解决问题**：尚未完成的任务

对话历史：
---
{conversation}
---

请用中文输出简洁的摘要（不超过 500 字）。"""


def estimate_tokens(messages: List[BaseMessage]) -> int:
    """估算消息列表占用的 token 数（启发式，无需 tokenizer）。

    中文按 1 字符 ≈ 1 token，其余按 4 字符 ≈ 1 token，
    每条消息另加少量结构开销，工具调用参数按 JSON 长度估算。
    """
    total = 0
    for msg in messages:
        total += MESSAGE_OVERHEAD_TOKENS
        total += _estimate_text_tokens(_content_text(msg))
        for tc in getattr(msg, "tool_calls", None) or []:
            total += _estimate_text_tokens(json.dumps(tc, ensure_ascii=False, default=str))
    return total


def exceeds_context_window(
    messages: List[BaseMessage],
    context_window: int = DEFAULT_CONTEXT_WINDOW,
) -> bool:
    """判断消息是否仍超过上下文窗口（L4 全量摘要的触发条件）。"""
    return estimate_tokens(messages) > context_window


def _content_text(msg: BaseMessage) -> str:
    content = msg.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text") or part.get("content") or ""
                parts.append(str(text))
        return "\n".join(parts)
    return ""


def _estimate_text_tokens(text: str) -> int:
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return cjk + max(1, (other + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN)


def compact_messages(
    messages: List[BaseMessage],
    context: Optional[Any] = None,
    llm: Optional[Any] = None,
    trigger_count: int = DEFAULT_TRIGGER_COUNT,
    keep_recent: int = DEFAULT_KEEP_RECENT,
    force: bool = False,
) -> List[BaseMessage]:
    """压缩消息列表，用摘要替换早期消息。

    优先级：
    1. Session Memory（零 API 调用）
    2. LLM 生成摘要（兜底）
    3. 跳过压缩（无 session_memory 且无 llm）

    Args:
        messages: 完整消息列表。
        context: TradingContext 实例（含 session_memory_manager）。
        llm: LangChain ChatModel 实例（用于 LLM 摘要）。
        trigger_count: 触发压缩的消息数阈值。
        keep_recent: 保留最近的消息数。
        force: 为 True 时跳过消息数阈值检查，由调用方决定是否压缩
            （如管线中 L3/L1/L2 处理后仍超过上下文窗口时触发）。

    Returns:
        压缩后的消息列表。
    """
    if not force and len(messages) <= trigger_count:
        return list(messages)

    if force:
        # 强制模式下消息数很少也要压缩（少量超大消息场景），至少保留最近 1 条
        keep_recent = max(1, min(keep_recent, len(messages) - 1))

    if keep_recent >= len(messages):
        return list(messages)

    split_idx = len(messages) - keep_recent
    while split_idx > 1 and isinstance(messages[split_idx], ToolMessage):
        split_idx -= 1

    head = messages[:split_idx]
    tail = messages[split_idx:]

    summary = _get_summary(head, context, llm)

    if not summary:
        logger.warning("[compactor] 无法生成摘要，跳过 L4 压缩")
        return list(messages)

    compact_msg = SystemMessage(
        content=COMPACT_SYSTEM_PROMPT_TEMPLATE.format(summary=summary)
    )
    result = [compact_msg] + list(tail)

    if context is not None:
        _update_context(context, summary)

    logger.info(
        f"[compactor] L4 压缩: {len(messages)} -> {len(result)} 条消息 "
        f"(保留最近 {keep_recent} 条)"
    )
    return result


def _get_summary(
    head: List[BaseMessage],
    context: Optional[Any],
    llm: Optional[Any],
) -> str:
    """获取摘要，优先 Session Memory，回退 LLM。"""
    session_memory = _get_session_memory(context)
    if session_memory:
        logger.info("[compactor] 使用 Session Memory（零 API 调用）")
        return session_memory

    if llm is not None:
        logger.info("[compactor] Session Memory 不可用，调用 LLM 生成摘要")
        return _generate_summary_with_llm(head, llm)

    return ""


def _get_session_memory(context: Optional[Any]) -> str:
    """从 context 获取 session_memory。"""
    if context is None:
        return ""

    manager = getattr(context, "session_memory_manager", None)
    if manager is not None:
        return manager.get()

    return getattr(context, "session_memory", "") or ""


def _generate_summary_with_llm(messages: List[BaseMessage], llm: Any) -> str:
    """调用 LLM 生成结构化摘要。"""
    conversation_parts = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            conversation_parts.append(f"用户: {msg.content[:200]}")
        elif isinstance(msg, AIMessage):
            content = msg.content[:200] if msg.content else "[工具调用]"
            conversation_parts.append(f"助手: {content}")
        elif isinstance(msg, SystemMessage):
            conversation_parts.append(f"系统: {msg.content[:100]}")
        elif isinstance(msg, ToolMessage):
            conversation_parts.append(f"工具结果: {msg.content[:100]}...")

    conversation = "\n".join(conversation_parts)
    if len(conversation) > 3000:
        conversation = conversation[:3000] + "\n...(已截断)"

    prompt = LLM_SUMMARY_PROMPT.format(conversation=conversation)

    try:
        response = llm.invoke([HumanMessage(content=prompt)])
        summary = response.content if hasattr(response, "content") else str(response)
        return summary.strip()
    except Exception as e:
        logger.error(f"[compactor] LLM 摘要生成失败: {e}")
        return ""


def _update_context(context: Any, summary: str) -> None:
    """更新 context 的 session_memory 和 last_compact_at。"""
    manager = getattr(context, "session_memory_manager", None)
    if manager is not None:
        manager.update_from_compaction(summary)

    context.last_compact_at = datetime.now().isoformat()
