"""agent_loop 核心：messages[] -> LLM -> stop_reason -> 工具执行/退出。

这是整个动态 Agent Loop 的心脏。循环流程：
1. 将 messages[] 发送给 LLM
2. 检查响应的 stop_reason
3. 如果是 "tool_use"：提取 tool_calls，执行工具，将结果追加到 messages
4. 如果是 "end_turn"：返回最终响应，退出循环
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from tradingcc.agent_loop.tool import ToolRegistry
from tradingcc.agent_loop.trimmer import trim_messages
from tradingcc.agent_loop.compressor import compress_tools
from tradingcc.agent_loop.persister import persist_large_results
from tradingcc.agent_loop.compactor import (
    DEFAULT_CONTEXT_WINDOW,
    compact_messages,
    exceeds_context_window,
)
from tradingcc.agent_loop.types import ToolResult

logger = logging.getLogger(__name__)


def preprocess_for_send(messages: List[BaseMessage]) -> List[BaseMessage]:
    """发送前压缩管线：L3 大结果落盘 -> L1 裁剪旧消息 -> L2 压缩旧工具结果。"""
    processed = persist_large_results(messages)
    processed = trim_messages(processed)
    processed = compress_tools(processed)
    return processed


@dataclass
class AgentLoopConfig:
    """agent_loop 配置。

    Attributes:
        max_iterations: 最大循环次数，防止无限循环。
        max_tokens: LLM 单次响应最大 token 数。
        temperature: LLM 温度参数。
        model: 模型名称。
        context_window: 输入上下文窗口（估算 token 上限）。
            L3/L1/L2 处理后仍超过该值时触发 L4 全量摘要。
    """

    max_iterations: int = 100
    max_tokens: int = 4096
    temperature: float = 0.7
    model: str = ""
    context_window: int = DEFAULT_CONTEXT_WINDOW


@dataclass
class AgentLoopResult:
    """agent_loop 执行结果。

    Attributes:
        messages: 完整的消息历史（包含所有工具调用和结果）。
        final_response: LLM 最终文本响应。
        iterations: 实际循环次数。
        tool_calls_count: 总工具调用次数。
        elapsed_seconds: 总耗时。
        stop_reason: 最终停止原因（"end_turn" / "max_iterations"）。
        extra: 扩展数据（如 TradingContext）。
    """

    messages: List[BaseMessage] = field(default_factory=list)
    final_response: str = ""
    iterations: int = 0
    tool_calls_count: int = 0
    elapsed_seconds: float = 0.0
    stop_reason: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)


def agent_loop(
    llm: Any,
    messages: List[BaseMessage],
    tool_registry: ToolRegistry,
    system_prompt: str = "",
    config: Optional[AgentLoopConfig] = None,
    progress_callback: Optional[Callable[[str], None]] = None,
    context: Optional[Any] = None,
) -> AgentLoopResult:
    """执行 agent_loop 主循环。

    核心流程：
    1. messages[] -> LLM
    2. 判断 stop_reason
    3. "tool_use" -> 执行工具 -> 结果追加到 messages -> 回到 1
    4. "end_turn" -> 返回最终响应

    Args:
        llm: LangChain ChatModel 实例（已 bind_tools 或原始实例）。
        messages: 初始消息列表（通常以 HumanMessage 开始）。
        tool_registry: 已注册所有工具的 ToolRegistry。
        system_prompt: 系统提示词（可选）。
        config: 循环配置。
        progress_callback: 进度回调（每轮开始时调用）。
        context: TradingContext 实例（用于 L4 压缩，可选）。

    Returns:
        AgentLoopResult，包含完整消息历史和最终响应。
    """
    cfg = config or AgentLoopConfig()
    start_time = time.time()

    # 构建完整消息列表（系统提示 + 用户消息）
    full_messages: List[BaseMessage] = []
    if system_prompt:
        full_messages.append(SystemMessage(content=system_prompt))
    full_messages.extend(messages)

    # 绑定工具到 LLM
    tool_schemas = tool_registry.list_schemas()
    if tool_schemas:
        llm_with_tools = llm.bind_tools(tool_schemas)
    else:
        llm_with_tools = llm

    iterations = 0
    tool_calls_total = 0

    logger.info(f"[agent_loop] 开始执行, 初始消息数: {len(full_messages)}")

    while iterations < cfg.max_iterations:
        iterations += 1

        if progress_callback:
            progress_callback(f"迭代 {iterations}")

        # 步骤 1: 压缩管线 L3 -> L1 -> L2；仍超上下文窗口才触发 L4 全量摘要
        send_messages = preprocess_for_send(full_messages)

        if exceeds_context_window(send_messages, cfg.context_window):
            logger.info(
                f"[agent_loop] 迭代 {iterations}: L3/L1/L2 处理后仍超上下文窗口 "
                f"(估算 {cfg.context_window} tokens), 触发 L4 全量摘要"
            )
            compacted = compact_messages(full_messages, context=context, llm=llm, force=True)
            if len(compacted) < len(full_messages):
                full_messages = compacted
                send_messages = preprocess_for_send(full_messages)

        logger.debug(f"[agent_loop] 迭代 {iterations}, 消息数: {len(send_messages)} (原始 {len(full_messages)})")
        response: AIMessage = llm_with_tools.invoke(send_messages)

        # 将 AI 响应追加到消息历史
        full_messages.append(response)

        # 步骤 2: 判断 stop_reason
        # LangChain AIMessage 的 tool_calls 非空 => stop_reason == "tool_use"
        tool_calls = getattr(response, "tool_calls", None) or []

        if not tool_calls:
            # stop_reason == "end_turn"：LLM 不再请求工具，返回最终响应
            logger.info(f"[agent_loop] end_turn, 迭代 {iterations}")
            break

        # 步骤 3: "tool_use" -> 执行工具
        logger.info(f"[agent_loop] tool_use, {len(tool_calls)} 个工具调用")

        for tc in tool_calls:
            tool_calls_total += 1
            tool_name = tc.get("name", "")
            tool_args = tc.get("args", {})
            tool_use_id = tc.get("id", "")

            logger.info(f"[agent_loop] 执行工具: {tool_name}, 参数: {tool_args}")

            if progress_callback:
                progress_callback(f"工具: {tool_name}")

            # 执行工具
            result: ToolResult = tool_registry.execute(tool_name, **tool_args)
            result.tool_use_id = tool_use_id

            # 将工具结果追加到消息历史（ToolMessage 必须关联 tool_call_id）
            tool_msg = ToolMessage(
                content=result.to_content(),
                tool_call_id=tool_use_id,
            )
            full_messages.append(tool_msg)

            if result.is_error:
                logger.warning(f"[agent_loop] 工具 '{tool_name}' 失败: {result.error}")
            else:
                output_preview = result.output[:200].replace("\n", " ")
                logger.info(f"[agent_loop] 工具 '{tool_name}' 成功, 输出: {output_preview}...")

        # 回到循环顶部，将更新后的 messages[] 再次发送给 LLM

    else:
        # 达到最大迭代次数
        logger.warning(f"[agent_loop] 达到最大迭代次数 ({cfg.max_iterations})")

    # 提取最终响应
    final_response = ""
    for msg in reversed(full_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final_response = msg.content
            break

    elapsed = time.time() - start_time

    logger.info(
        f"[agent_loop] 完成: {iterations} 次迭代, "
        f"{tool_calls_total} 次工具调用, "
        f"耗时 {elapsed:.1f}s"
    )

    return AgentLoopResult(
        messages=full_messages,
        final_response=final_response,
        iterations=iterations,
        tool_calls_count=tool_calls_total,
        elapsed_seconds=elapsed,
        stop_reason="end_turn" if not tool_calls else "max_iterations",
    )
