"""TradingCC 交互式命令行入口。

用法:
    python main.py                    # 使用默认配置启动
    python main.py --company AAPL     # 预设股票代码
    python main.py --date 2024-05-10  # 预设交易日期
"""

import os
import sys

# 确保父目录在 sys.path 中，使 tradingcc 包可被导入
_PARENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

import argparse
import logging
import time
from typing import Any, List, Optional

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from tradingcc.config import create_llm, get_config
from tradingcc.agent_loop import (
    AgentLoopConfig,
    TradingContext,
    ToolRegistry,
    build_system_prompt,
    parse_output,
)
from tradingcc.agent_loop.loop import preprocess_for_send
from tradingcc.agent_loop.compactor import compact_messages, exceeds_context_window
from tradingcc.memory import MemoryStore
from tradingcc.memory.extractor import MemoryExtractor
from tradingcc.agent_loop.session_memory import SessionMemoryManager
from tradingcc.tools import register_all_tools, register_todo_tool, register_task_system_tools
from tradingcc.tools import register_task_tool, register_investment_debate_tool, register_risk_debate_tool
from tradingcc.sub_agents import SubAgentRegistry, register_all_sub_agents
from tradingcc.task_system import reset_interrupted_tasks, load_pending_tasks
from tradingcc.display import render_ai_response, render_tool_call as _rich_tool_call, render_tool_result as _rich_tool_result
from tradingcc.hooks import HookRegistry
from tradingcc.hooks.memory_hooks import create_memory_extraction_hook
from tradingcc.hooks.task_hooks import create_task_progress_hook, create_task_status_hook

logger = logging.getLogger(__name__)


VERSION = "0.3.0"

# settings.yaml data_sources 键 → 环境变量名
DATA_SOURCE_ENV_MAP = {
    "tushare_token": "TUSHARE_TOKEN",
    "alpha_vantage_key": "ALPHA_VANTAGE_API_KEY",
    "finnhub_api_key": "FINNHUB_API_KEY",
    "google_api_key": "GOOGLE_API_KEY",
    "dashscope_api_key": "DASHSCOPE_API_KEY",
    "deepseek_api_key": "DEEPSEEK_API_KEY",
}

_PLACEHOLDER_PREFIXES = ("your_", "xxx", "changeme", "sk-xxx")


def _is_placeholder(value: str) -> bool:
    """判断值是否为占位符（非真实 API key）。"""
    v = value.strip().lower()
    return any(v.startswith(p) for p in _PLACEHOLDER_PREFIXES) or not v


def bridge_data_sources_to_env(cfg) -> List[str]:
    """将 settings.yaml 中的 data_sources 注入到环境变量。

    规则：仅当环境变量未设置或为占位符时，才用 settings.yaml 的值覆盖。
    已配置真实 key 的环境变量不会被覆盖。

    Returns:
        实际注入的环境变量名列表。
    """
    data_sources = getattr(cfg, "data_sources", {}) or {}
    bridged = []

    for yaml_key, env_name in DATA_SOURCE_ENV_MAP.items():
        yaml_value = data_sources.get(yaml_key, "")
        if not yaml_value or _is_placeholder(str(yaml_value)):
            continue

        current_env = os.environ.get(env_name, "")
        if current_env and not _is_placeholder(current_env):
            continue

        os.environ[env_name] = str(yaml_value)
        bridged.append(env_name)

    return bridged

BANNER = f"""
╔══════════════════════════════════════════════════════╗
║          TradingCC - 智能投资分析助手  v{VERSION}       ║
╠══════════════════════════════════════════════════════╣
║  输入股票分析任务开始对话，输入 /help 查看可用命令      ║
╚══════════════════════════════════════════════════════╝
"""

HELP_TEXT = """
可用命令:
  /help              显示此帮助信息
  /status            查看当前分析状态
  /set <股票> [日期]  设置分析目标（如 /set AAPL 2024-05-10）
  /tools             列出所有已注册工具
  /check             检查数据源可用性
  /clear             清空对话历史
  /quit  或  /exit   退出程序
"""


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def print_color(text: str, color: str) -> None:
    colors = {
        "green": "\033[32m",
        "cyan": "\033[36m",
        "yellow": "\033[33m",
        "red": "\033[31m",
        "dim": "\033[2m",
        "bold": "\033[1m",
        "reset": "\033[0m",
    }
    c = colors.get(color, "")
    r = colors["reset"]
    print(f"{c}{text}{r}")


def print_tool_call(name: str, args: dict) -> None:
    _rich_tool_call(name, args)


def print_tool_result(name: str, content: str, is_error: bool) -> None:
    _rich_tool_result(name, content, is_error)


def check_data_sources() -> None:
    """检查并打印所有数据源的可用性状态。"""
    print_color("\n=== 数据源可用性检查 ===\n", "bold")

    checks = [
        ("Tushare (A股数据)", "TUSHARE_TOKEN", True),
        ("Finnhub (美股数据)", "FINNHUB_API_KEY", True),
        ("Alpha Vantage (美股基本面)", "ALPHA_VANTAGE_API_KEY", True),
        ("OpenAI (新闻搜索)", "OPENAI_API_KEY", True),
        ("Yahoo Finance (yfinance在线)", None, False),
        ("AKShare (A股/港股, 免费)", None, False),
        ("BaoStock (A股备用, 免费)", None, False),
        ("Google News (网页抓取)", None, False),
        ("中文财经 (网页抓取)", None, False),
    ]

    available = 0
    unavailable = 0

    for label, env_key, needs_key in checks:
        if needs_key:
            value = os.environ.get(env_key, "")
            if value and not _is_placeholder(value):
                masked = value[:6] + "****" + value[-4:] if len(value) > 10 else "****"
                print_color(f"  [OK]   {label}  ({env_key}={masked})", "green")
                available += 1
            else:
                status = "未设置" if not value else "占位符"
                print_color(f"  [FAIL] {label}  ({env_key}: {status})", "red")
                unavailable += 1
        else:
            print_color(f"  [OK]   {label}  (无需 API Key)", "green")
            available += 1

    print_color(f"\n  可用: {available}  不可用: {unavailable}", "cyan")

    if unavailable > 0:
        print_color("\n  提示: 在 settings.yaml 的 data_sources 中配置缺失的 key，", "dim")
        print_color("        或在 .env 文件中设置对应的环境变量。", "dim")

    print()


def handle_command(cmd: str, context: TradingContext, registry: ToolRegistry) -> Optional[str]:
    """处理斜杠命令。返回 None 表示正常继续，返回 'quit' 表示退出。"""
    parts = cmd.strip().split()
    command = parts[0].lower()

    if command in ("/quit", "/exit", "/q"):
        return "quit"

    elif command == "/help":
        print(HELP_TEXT)

    elif command == "/status":
        print_color("\n" + context.summary() + "\n", "cyan")

    elif command == "/set":
        if len(parts) < 2:
            print_color("用法: /set <股票代码> [日期]", "yellow")
        else:
            context.company = parts[1].upper()
            if len(parts) >= 3:
                context.trade_date = parts[2]
            mgr = context.session_memory_manager
            if mgr is not None:
                mgr._company = context.company
                mgr._trade_date = context.trade_date
                # 灵活生成 session_id
                if context.company and context.trade_date:
                    mgr._session_id = f"{context.company}_{context.trade_date}"
                elif context.company:
                    mgr._session_id = context.company
                # 如果都没有，保留原有的 session_id
            print_color(f"分析目标: {context.company}" +
                        (f" @ {context.trade_date}" if context.trade_date else ""), "green")

    elif command == "/tools":
        tools = registry.list_tools()
        print_color(f"\n已注册 {len(tools)} 个工具:", "cyan")
        for t in tools:
            tool_obj = registry.get(t)
            desc = tool_obj.description[:60] if tool_obj else ""
            print(f"  - {t}: {desc}")
        print()

    elif command == "/check":
        check_data_sources()

    elif command == "/clear":
        return "clear"

    else:
        print_color(f"未知命令: {command}，输入 /help 查看帮助", "yellow")

    return None


def run_turn(
    user_input: str,
    llm: Any,
    llm_with_tools: Any,
    conversation: List[BaseMessage],
    system_prompt: str,
    registry: ToolRegistry,
    config: AgentLoopConfig,
    context: TradingContext,
    hook_registry: Any = None,
) -> str:
    """执行一轮对话：用户消息 → LLM → 工具调用循环 → 最终响应。"""
    conversation.append(HumanMessage(content=user_input))

    if hook_registry:
        hook_registry.fire("on_turn_start", user_input=user_input, context=context)

    full_messages: List[BaseMessage] = [SystemMessage(content=system_prompt)] + conversation
    total_tool_calls = 0
    final_response = ""

    for iteration in range(config.max_iterations):
        # 压缩管线 L3 -> L1 -> L2；仍超上下文窗口才触发 L4 全量摘要
        send_messages = preprocess_for_send(full_messages)

        # 调试：检查 reasoning_content 是否保留
        for i, msg in enumerate(send_messages):
            if hasattr(msg, 'additional_kwargs') and 'reasoning_content' in msg.additional_kwargs:
                logging.getLogger(__name__).debug(
                    f"[iteration {iteration}] send_messages[{i}] has reasoning_content"
                )

        if exceeds_context_window(send_messages, config.context_window):
            compacted = compact_messages(full_messages, context=context, llm=llm, force=True)
            if len(compacted) < len(full_messages):
                full_messages = compacted
                send_messages = preprocess_for_send(full_messages)

        if hook_registry:
            hook_registry.fire("on_before_llm", messages=send_messages, context=context)

        response: AIMessage = llm_with_tools.invoke(send_messages)

        if hook_registry:
            hook_registry.fire("on_after_llm", response=response, context=context)

        # 调试：检查 LLM 响应是否包含 reasoning_content
        if hasattr(response, 'additional_kwargs'):
            if 'reasoning_content' in response.additional_kwargs:
                logging.getLogger(__name__).debug(
                    f"[iteration {iteration}] LLM response has reasoning_content "
                    f"({len(response.additional_kwargs['reasoning_content'])} chars)"
                )
            else:
                logging.getLogger(__name__).debug(
                    f"[iteration {iteration}] LLM response has NO reasoning_content"
                )

        full_messages.append(response)
        conversation.append(response)

        tool_calls = getattr(response, "tool_calls", None) or []

        if not tool_calls:
            final_response = response.content or ""
            break

        for tc in tool_calls:
            total_tool_calls += 1
            tool_name = tc.get("name", "")
            tool_args = tc.get("args", {})
            tool_use_id = tc.get("id", "")

            print_tool_call(tool_name, tool_args)

            if hook_registry:
                hook_registry.fire(
                    "on_before_tool",
                    tool_name=tool_name, tool_args=tool_args, context=context,
                )

            result = registry.execute(tool_name, **tool_args)
            content = result.to_content()

            if hook_registry:
                hook_registry.fire(
                    "on_after_tool",
                    tool_name=tool_name, tool_args=tool_args,
                    result=result, context=context,
                )

            print_tool_result(tool_name, content, result.is_error)

            tool_msg = ToolMessage(content=content, tool_call_id=tool_use_id)
            full_messages.append(tool_msg)
            conversation.append(tool_msg)

    else:
        final_response = "(达到最大迭代次数)"

    if hook_registry:
        hook_registry.fire(
            "on_turn_end",
            response=final_response, context=context, conversation=conversation,
        )

    return final_response


def main() -> None:
    parser = argparse.ArgumentParser(description="TradingCC 智能投资分析助手")
    parser.add_argument("--company", "-c", default="", help="预设股票代码")
    parser.add_argument("--date", "-d", default="", help="交易日期 (YYYY-MM-DD)")
    parser.add_argument("--config", default=None, help="配置文件路径")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细日志")
    args = parser.parse_args()

    setup_logging("DEBUG" if args.verbose else "WARNING")

    cfg = get_config()

    bridged = bridge_data_sources_to_env(cfg)

    llm = create_llm(cfg.llm)

    registry = ToolRegistry()
    total = register_all_tools(registry)
    register_todo_tool(registry)
    task_store = register_task_system_tools(registry)

    reset_ids = reset_interrupted_tasks(task_store)
    if reset_ids:
        logging.getLogger(__name__).info(
            f"任务恢复: 已重置 {len(reset_ids)} 个中断任务: {reset_ids}"
        )

    memory_store = MemoryStore(base_dir=".")

    session_mgr = SessionMemoryManager(
        company=args.company.upper(),
        trade_date=args.date,
        persist_dir=".session",
    )
    session_mgr.load()

    context = TradingContext(
        company=args.company.upper(),
        trade_date=args.date,
        memory_store=memory_store,
        session_memory_manager=session_mgr,
        task_store=task_store,
    )

    # 子 Agent 系统：4 个专业分析师
    sub_agent_registry = SubAgentRegistry()
    register_all_sub_agents(sub_agent_registry, llm=llm, context=context)
    register_task_tool(registry, sub_agent_registry, context=context)

    # 辩论系统
    register_investment_debate_tool(registry, debate_llm=llm, context=context)
    register_risk_debate_tool(registry, llm=llm, context=context)

    hook_registry = HookRegistry()
    hook_registry.register("on_after_tool", create_task_progress_hook(task_store))
    hook_registry.register("on_turn_end", create_memory_extraction_hook(llm, memory_store))
    hook_registry.register("on_turn_end", create_task_status_hook(task_store))

    loop_cfg = AgentLoopConfig(
        max_iterations=cfg.agent_loop.max_iterations,
        max_tokens=cfg.agent_loop.max_tokens,
        temperature=cfg.agent_loop.temperature,
        context_window=cfg.agent_loop.context_window,
    )

    tool_schemas = registry.list_schemas()
    llm_with_tools = llm.bind_tools(tool_schemas) if tool_schemas else llm

    print(BANNER)
    print_color(f"  LLM: {cfg.llm.provider}/{cfg.llm.model}", "dim")
    print_color(f"  工具: {len(registry)} 个已注册", "dim")
    if bridged:
        print_color(f"  配置桥接: {', '.join(bridged)} (从 settings.yaml 注入)", "green")
    if context.company:
        print_color(f"  分析目标: {context.company}" +
                    (f" @ {context.trade_date}" if context.trade_date else ""), "dim")

    existing_memories = memory_store.list()
    if existing_memories:
        print_color(f"  记忆: {len(existing_memories)} 条长期记忆已加载", "green")
    else:
        print_color(f"  记忆: 系统已激活（暂无历史记忆）", "dim")

    pending = load_pending_tasks(task_store)
    if pending:
        print_color(f"  任务: {len(pending)} 个未完成任务待处理", "green")
    else:
        print_color(f"  任务: 任务系统已激活", "dim")
    print()

    conversation: List[BaseMessage] = []
    turn_count = 0

    while True:
        try:
            user_input = input("\033[1m你> \033[0m").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见!")
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            cmd_result = handle_command(user_input, context, registry)
            if cmd_result == "quit":
                print("再见!")
                break
            elif cmd_result == "clear":
                conversation.clear()
                print_color("对话历史已清空", "green")
            continue

        turn_count += 1
        system_prompt = build_system_prompt(
            "你是一个专业的投资分析团队。你可以调用各种工具来获取股票数据、"
            "进行技术分析、情绪分析、新闻分析和基本面分析。\n"
            "请在分析完成后用 [REPORT:<类型>]...报告内容...[/REPORT] 标记输出报告。\n"
            "类型可选: market, sentiment, news, fundamentals, investment_plan, final_decision\n"
            "\n"
            "=== 分析工作流程 ===\n"
            "1. 使用 task 工具调用子 Agent 完成 4 项基础分析：\n"
            "   - task(agent_type=\"market_analyst\", task_description=\"分析 XXX 的市场走势\")\n"
            "   - task(agent_type=\"sentiment_analyst\", task_description=\"分析 XXX 的市场情绪\")\n"
            "   - task(agent_type=\"news_analyst\", task_description=\"分析 XXX 的相关新闻\")\n"
            "   - task(agent_type=\"fundamentals_analyst\", task_description=\"分析 XXX 的基本面\")\n"
            "2. 4 项分析完成后，调用 start_investment_debate 启动投资辩论（Bull vs Bear）\n"
            "3. 辩论产出投资计划后，调用 start_risk_debate 启动风险评估\n"
            "4. 风险辩论产出最终决策后，汇总输出完整分析报告\n"
            "\n"
            "=== 任务管理系统 ===\n"
            "对于复杂的多步骤分析，请使用任务管理系统规划和追踪进度：\n"
            "- create_task: 创建分析任务（可设置 blocked_by 前置依赖）\n"
            "- list_tasks: 查看所有任务状态\n"
            "- claim_task: 认领一个待执行的任务\n"
            "- complete_task: 完成已认领的任务并记录结果\n"
            "工作流程: 先用 create_task 规划步骤和依赖关系，然后逐步 claim → 执行 → complete。",
            context,
        )

        print_color(f"\n--- 第 {turn_count} 轮 ---", "dim")
        start = time.time()

        try:
            response = run_turn(
                user_input=user_input,
                llm=llm,
                llm_with_tools=llm_with_tools,
                conversation=conversation,
                system_prompt=system_prompt,
                registry=registry,
                config=loop_cfg,
                context=context,
                hook_registry=hook_registry,
            )
        except Exception as e:
            print_color(f"\nLLM 调用失败: {e}", "red")
            logging.getLogger(__name__).debug("详细错误", exc_info=True)
            continue

        elapsed = time.time() - start

        if response:
            extracted = parse_output(response, context)
            if extracted:
                for rtype in extracted:
                    print_color(f"  [报告已提取] {rtype}", "green")
                    session_mgr.update_from_milestone(
                        "report_completed",
                        f"{rtype} ({len(extracted[rtype])} 字)",
                    )
                    # 将报告存入记忆
                    try:
                        report_name = f"report_{rtype}_{context.company}_{turn_count}"
                        memory_store.save(
                            content=extracted[rtype][:500],
                            name=report_name,
                            description=f"{context.company} {rtype} 分析报告",
                            tags=[context.company, rtype],
                        )
                        logger.info(f"[记忆] 报告已存入记忆: {report_name}")
                    except Exception as e:
                        logger.warning(f"[记忆] 报告存储失败: {e}")

            render_ai_response(response)

        print_color(f"  ({elapsed:.1f}s)", "dim")


if __name__ == "__main__":
    main()
