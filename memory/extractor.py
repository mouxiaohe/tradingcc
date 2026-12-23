"""记忆提取器。

在主 Agent 每轮对话结束前调用，判断是否有值得记住的新规律。
支持显式触发（用户说"记住..."）和启发式触发（LLM 判断有价值）。
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, List, Optional

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.memory.memory_store import MemoryItem, MemoryStore

logger = logging.getLogger(__name__)

EXPLICIT_PATTERN = re.compile(
    r"(?:请?记住|记录一下|remember)\s*[：:]\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)

HEURISTIC_PROMPT = """你是一个投资分析助手。请分析以下对话，判断是否有值得长期记住的投资规律或模式。

当前分析标的: {company}

=== 最近对话 ===
{conversation}

=== 判断标准 ===
值得记住的内容：
- 该股票的特定行为模式（如财报反应、波动规律）
- 行业内的因果关系或领先指标
- 反复出现的技术形态或情绪模式
- 重要的风险信号或预警指标

不值得记住的内容：
- 一次性的数据查询结果
- 常规的分析步骤
- 已经在报告中详细记录的内容

如果发现有价值的规律，以 JSON 格式输出：
{{"should_remember": true, "memories": [{{"name": "英文标识", "description": "一句话摘要", "content": "详细规律", "tags": ["标签1"]}}]}}

如果没有值得记住的内容：
{{"should_remember": false, "memories": []}}

仅输出 JSON，不要输出其他内容。"""

MAX_CONVERSATION_MSGS = 10
MAX_CONVERSATION_CHARS = 300


@dataclass
class _ExtractedMemory:
    name: str
    description: str
    content: str
    tags: List[str]


class MemoryExtractor:
    """记忆提取器。

    在 Agent 每轮对话结束后调用，通过显式或启发式方式
    判断是否有值得记住的规律，并写入 MemoryStore。
    """

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        store: MemoryStore,
    ) -> None:
        self.llm = llm
        self.context = context
        self.store = store

    def extract(self, messages: List[BaseMessage]) -> List[str]:
        """主入口：提取并保存记忆。

        先检查显式触发，未命中则尝试启发式触发。

        Args:
            messages: 完整对话消息列表。

        Returns:
            保存的记忆 name 列表。
        """
        items = self._check_explicit(messages)
        if items:
            logger.info(f"[MemoryExtractor] 显式触发: {len(items)} 条记忆")
        else:
            items = self._check_heuristic(messages)
            if items:
                logger.info(f"[MemoryExtractor] 启发式触发: {len(items)} 条记忆")

        return self._save_items(items)

    def _check_explicit(
        self, messages: List[BaseMessage]
    ) -> List[_ExtractedMemory]:
        """扫描用户消息中的显式触发（"记住..."）。"""
        items: List[_ExtractedMemory] = []
        for msg in messages:
            if not isinstance(msg, HumanMessage):
                continue
            text = msg.content.strip()
            m = EXPLICIT_PATTERN.search(text)
            if m:
                content = m.group(1).strip()
                if content:
                    name = f"explicit_{int(time.time())}_{len(items)}"
                    desc = content[:30] + ("..." if len(content) > 30 else "")
                    items.append(_ExtractedMemory(
                        name=name,
                        description=desc,
                        content=content,
                        tags=[self.context.company] if self.context.company else [],
                    ))
        return items

    def _check_heuristic(
        self, messages: List[BaseMessage]
    ) -> List[_ExtractedMemory]:
        """调用 LLM 判断对话中是否有值得记住的规律。"""
        conversation = self._format_conversation(messages)
        if not conversation:
            return []

        prompt = HEURISTIC_PROMPT.format(
            company=self.context.company or "未知",
            conversation=conversation,
        )

        try:
            response = self.llm.invoke([
                SystemMessage(content=prompt),
                HumanMessage(content="请判断是否有值得记住的内容。"),
            ])
            raw = response.content if hasattr(response, "content") else str(response)
            return self._parse_llm_result(raw)
        except Exception as e:
            logger.warning(f"[MemoryExtractor] 启发式判断失败: {e}")
            return []

    def _format_conversation(self, messages: List[BaseMessage]) -> str:
        """取最近 N 条消息构建对话摘要。"""
        recent = messages[-MAX_CONVERSATION_MSGS:]
        lines = []
        for msg in recent:
            role = "用户" if isinstance(msg, HumanMessage) else "助手"
            content = msg.content if hasattr(msg, "content") else str(msg)
            if len(content) > MAX_CONVERSATION_CHARS:
                content = content[:MAX_CONVERSATION_CHARS] + "..."
            lines.append(f"{role}: {content}")
        return "\n".join(lines)

    def _parse_llm_result(self, raw: str) -> List[_ExtractedMemory]:
        """从 LLM 输出中解析记忆列表 JSON。"""
        text = raw.strip()

        if "```json" in text:
            start = text.index("```json") + 7
            end = text.index("```", start)
            text = text[start:end].strip()
        elif "```" in text:
            start = text.index("```") + 3
            end = text.index("```", start)
            text = text[start:end].strip()

        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end != -1:
            text = text[brace_start:brace_end + 1]

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(f"[MemoryExtractor] 无法解析 LLM 输出: {raw[:200]}")
            return []

        if not data.get("should_remember", False):
            return []

        memories = data.get("memories", [])
        if not isinstance(memories, list):
            return []

        items: List[_ExtractedMemory] = []
        for m in memories:
            if not isinstance(m, dict) or "content" not in m:
                continue
            name = str(m.get("name", f"heuristic_{int(time.time())}_{len(items)}"))
            desc = str(m.get("description", ""))
            content = str(m["content"])
            tags = list(m.get("tags") or [])
            items.append(_ExtractedMemory(
                name=name,
                description=desc,
                content=content,
                tags=tags,
            ))
        return items

    def _save_items(self, items: List[_ExtractedMemory]) -> List[str]:
        """保存记忆到 MemoryStore，跳过已存在的同名记忆。"""
        saved: List[str] = []
        for item in items:
            existing = self.store.load_item(item.name)
            if existing is not None:
                logger.info(f"[MemoryExtractor] 跳过已存在记忆: {item.name}")
                continue
            self.store.save(
                content=item.content,
                name=item.name,
                description=item.description,
                tags=item.tags,
            )
            saved.append(item.name)
        return saved
