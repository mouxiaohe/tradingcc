"""测试运行：分析台积电走势，捕获超时和错误。"""

import os
import sys
import time
import traceback

# tradingcc/ 目录
_TRADINGCC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# TradingAgents-CN-main/ 目录（tradingcc 的父目录）
_PARENT_DIR = os.path.dirname(_TRADINGCC_DIR)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)
if _TRADINGCC_DIR not in sys.path:
    sys.path.insert(0, _TRADINGCC_DIR)

os.environ["PYTHONIOENCODING"] = "utf-8"

from tradingcc.config import create_llm, get_config
from tradingcc.main import bridge_data_sources_to_env
from tradingcc.agent_loop import (
    AgentLoopConfig,
    TradingContext,
    ToolRegistry,
    build_system_prompt,
    parse_output,
)
from tradingcc.agent_loop.loop import preprocess_for_send
from tradingcc.agent_loop.compactor import compact_messages, exceeds_context_window
from tradingcc.tools import register_all_tools, register_todo_tool

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage


def main():
    cfg = get_config()
    bridged = bridge_data_sources_to_env(cfg)
    print(f"[配置] LLM: {cfg.llm.provider}/{cfg.llm.model}")
    print(f"[配置] 桥接: {bridged}")

    llm = create_llm(cfg.llm)

    registry = ToolRegistry()
    register_all_tools(registry)
    register_todo_tool(registry)
    print(f"[配置] 工具: {len(registry)} 个")

    context = TradingContext(company="2330", trade_date="2026-08-11")

    loop_cfg = AgentLoopConfig(
        max_iterations=cfg.agent_loop.max_iterations,
        max_tokens=cfg.agent_loop.max_tokens,
        temperature=cfg.agent_loop.temperature,
    )

    tool_schemas = registry.list_schemas()
    llm_with_tools = llm.bind_tools(tool_schemas) if tool_schemas else llm

    user_input = "分析一下台积电 (2330)最近走势"
    system_prompt = build_system_prompt(
        "你是一个专业的投资分析团队。你可以调用各种工具来获取股票数据、"
        "进行技术分析、情绪分析、新闻分析和基本面分析。\n"
        "请在分析完成后用 [REPORT:<类型>]...报告内容...[/REPORT] 标记输出报告。\n"
        "类型可选: market, sentiment, news, fundamentals, investment_plan, final_decision",
        context,
    )

    conversation = []
    conversation.append(HumanMessage(content=user_input))
    full_messages = [SystemMessage(content=system_prompt)] + conversation

    print(f"\n[输入] {user_input}")
    print(f"[开始] {time.strftime('%H:%M:%S')}")
    start_time = time.time()

    for iteration in range(loop_cfg.max_iterations):
        iter_start = time.time()
        print(f"\n--- 迭代 {iteration + 1} ---")

        try:
            # 压缩管线 L3 -> L1 -> L2；仍超上下文窗口才触发 L4 全量摘要
            send_messages = preprocess_for_send(full_messages)

            if exceeds_context_window(send_messages, loop_cfg.context_window):
                compacted = compact_messages(full_messages, context=context, llm=llm, force=True)
                if len(compacted) < len(full_messages):
                    full_messages = compacted
                    send_messages = preprocess_for_send(full_messages)

            print(f"  [LLM调用] 消息数: {len(send_messages)}...", flush=True)
            response = llm_with_tools.invoke(send_messages)
            llm_elapsed = time.time() - iter_start
            print(f"  [LLM响应] {llm_elapsed:.1f}s, 类型: {type(response).__name__}")

        except Exception as e:
            elapsed = time.time() - start_time
            print(f"\n[FAIL] 迭代 {iteration + 1} LLM 调用异常 ({elapsed:.1f}s):")
            print(f"  错误类型: {type(e).__name__}")
            print(f"  错误信息: {e}")
            traceback.print_exc()
            break

        full_messages.append(response)
        conversation.append(response)

        tool_calls = getattr(response, "tool_calls", None) or []

        if not tool_calls:
            elapsed = time.time() - start_time
            print(f"\n[完成] end_turn, 总耗时: {elapsed:.1f}s")
            if response.content:
                print(f"\n[AI响应] (前500字):\n{response.content[:500]}")
            break

        print(f"  [工具调用] {len(tool_calls)} 个:")
        for tc in tool_calls:
            tool_name = tc.get("name", "")
            tool_args = tc.get("args", {})
            tool_use_id = tc.get("id", "")
            args_short = str(tool_args)[:120]
            print(f"    - {tool_name}({args_short})")

        for tc in tool_calls:
            tool_name = tc.get("name", "")
            tool_args = tc.get("args", {})
            tool_use_id = tc.get("id", "")

            tool_start = time.time()
            print(f"  [执行] {tool_name}...", end="", flush=True)

            try:
                result = registry.execute(tool_name, **tool_args)
                tool_elapsed = time.time() - tool_start
                content = result.to_content()
                status = "错误" if result.is_error else "完成"
                preview = content[:200].replace("\n", " ")
                print(f" {status} ({tool_elapsed:.1f}s) {preview}")
            except Exception as e:
                tool_elapsed = time.time() - tool_start
                print(f" 异常 ({tool_elapsed:.1f}s): {e}")
                content = f"工具执行异常: {e}"
                result = type('R', (), {'is_error': True, 'to_content': lambda self=content: self})()

            tool_msg = ToolMessage(content=content, tool_call_id=tool_use_id)
            full_messages.append(tool_msg)
            conversation.append(tool_msg)

    else:
        elapsed = time.time() - start_time
        print(f"\n[超时] 达到最大迭代次数 {loop_cfg.max_iterations}, 总耗时: {elapsed:.1f}s")

    total_elapsed = time.time() - start_time
    print(f"\n[结束] 总耗时: {total_elapsed:.1f}s")


if __name__ == "__main__":
    main()
