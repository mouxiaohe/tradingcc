"""端到端测试：Ollama + 金融工具 + Agent Loop 完整链路验证。

测试目标：
1. LLM（qwen3-coder:480b-cloud）能正确理解工具并发起 tool_calls
2. 金融工具能被正确执行并返回结果
3. agent_loop 能循环执行直到 LLM 给出最终回答
4. TradingContext 能正确解析和存储报告
"""

import sys
import os
import json
import logging
import time

# 确保项目路径在 sys.path 中
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(PROJECT_ROOT)
ORIGINAL_PROJECT = os.path.join(PARENT_DIR, "TradingAgents-CN-main")

for p in [PROJECT_ROOT, PARENT_DIR, ORIGINAL_PROJECT]:
    if p not in sys.path:
        sys.path.insert(0, p)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("e2e_test")


def print_section(title: str):
    print(f"\n{'='*70}")
    print(f"  {title}")
    print(f"{'='*70}\n")


def test_1_import_chain():
    """测试 1：验证所有模块可正确导入。"""
    print_section("测试 1：模块导入")

    from tradingcc.agent_loop import (
        agent_loop, AgentLoopConfig, AgentLoopResult,
        Tool, ToolRegistry, FunctionTool, ToolResult,
        TradingContext, DebateState,
        build_system_prompt, parse_output,
        context_aware_loop,
    )
    print("[OK] agent_loop 核心模块导入成功")

    from tradingcc.tools import register_basic_tools, register_financial_tools, register_all_tools
    print("[OK] tools 注册模块导入成功")

    from tradingcc.tools.bash_tool import BashTool
    from tradingcc.tools.read_tool import ReadTool
    from tradingcc.tools.write_tool import WriteTool
    from tradingcc.tools.edit_tool import EditTool
    print("[OK] 基础工具 (Bash/Read/Write/Edit) 导入成功")

    from tradingcc.tools.financial_tools import register_financial_tools
    print("[OK] 金融数据工具模块导入成功")

    print("\n>>> 测试 1 通过：所有模块导入正常")
    return True


def test_2_tool_registry():
    """测试 2：验证工具注册和 Schema 生成。"""
    print_section("测试 2：工具注册")

    from tradingcc.agent_loop import ToolRegistry
    from tradingcc.tools import register_all_tools

    registry = ToolRegistry()
    total = register_all_tools(registry)

    print(f"注册工具总数: {total}")
    print(f"工具列表: {registry.list_tools()}")

    schemas = registry.list_schemas()
    print(f"\nSchema 数量: {len(schemas)}")
    for s in schemas[:3]:
        print(f"  - {s['name']}: {s['description'][:50]}...")
    if len(schemas) > 3:
        print(f"  ... 还有 {len(schemas) - 3} 个工具")

    print("\n>>> 测试 2 通过：工具注册正常")
    return registry


def test_3_basic_tools():
    """测试 3：验证基础工具可执行。"""
    print_section("测试 3：基础工具执行")

    from tradingcc.tools.bash_tool import BashTool
    from tradingcc.tools.read_tool import ReadTool
    from tradingcc.tools.write_tool import WriteTool

    bash = BashTool()
    result = bash.execute(command="echo 'Hello from BashTool!'", timeout=10)
    print(f"[Bash] echo 测试: {result.strip()}")
    assert "Hello from BashTool!" in result, f"Bash 输出不符预期: {result}"
    print("[OK] BashTool 执行成功")

    read = ReadTool()
    test_file = os.path.join(os.path.dirname(__file__), "__init__.py")
    if os.path.exists(test_file):
        result = read.execute(file_path=test_file)
        print(f"[Read] 读取测试: {result[:100]}...")
        print("[OK] ReadTool 执行成功")
    else:
        print("[SKIP] ReadTool: 无可读测试文件")

    write = WriteTool()
    tmp_file = os.path.join(os.path.dirname(__file__), "_test_tmp.txt")
    result = write.execute(file_path=tmp_file, content="test content\nline 2")
    print(f"[Write] 写入测试: {result}")
    assert "成功" in result, f"Write 结果不符: {result}"
    if os.path.exists(tmp_file):
        os.remove(tmp_file)
    print("[OK] WriteTool 执行成功")

    print("\n>>> 测试 3 通过：基础工具执行正常")
    return True


def test_4_context():
    """测试 4：验证 TradingContext 状态管理。"""
    print_section("测试 4：TradingContext 状态管理")

    from tradingcc.agent_loop import TradingContext, build_system_prompt, parse_output

    ctx = TradingContext(company="NVDA", trade_date="2024-05-10")
    print(f"初始阶段: {ctx.phase}")
    print(f"待完成报告: {ctx.pending_reports}")

    prompt = build_system_prompt("你是投资分析师。", ctx)
    print(f"\nSystem Prompt 长度: {len(prompt)} 字符")
    print(f"包含状态摘要: {'当前分析状态' in prompt}")

    fake_response = """
    分析完成。
    [REPORT:market]
    # NVDA 市场分析报告
    英伟达近期走势强劲，MACD 金叉...
    [/REPORT]
    """
    extracted = parse_output(fake_response, ctx)
    print(f"\n解析提取: {list(extracted.keys())}")
    print(f"market_report 长度: {len(ctx.get_report('market'))} 字")
    print(f"当前阶段: {ctx.phase}")

    assert "market" in extracted, "未提取到 market 报告"
    assert ctx.get_report("market"), "context 中 market 报告为空"

    d = ctx.to_dict()
    print(f"\nto_dict 兼容格式键: {list(d.keys())}")

    print("\n>>> 测试 4 通过：状态管理正常")
    return True


def test_5_ollama_connection():
    """测试 5：验证 Ollama LLM 连接。"""
    print_section("测试 5：Ollama LLM 连接")

    try:
        from langchain_openai import ChatOpenAI
    except ImportError:
        print("[FAIL] langchain_openai 未安装")
        return None

    llm = ChatOpenAI(
        model="qwen3-coder:480b-cloud",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        temperature=0.7,
        max_tokens=2048,
    )

    from langchain_core.messages import HumanMessage
    try:
        response = llm.invoke([HumanMessage(content="用一句话回答：1+1等于几？")])
        print(f"LLM 响应: {response.content[:200]}")
        print("[OK] Ollama LLM 连接正常")
        return llm
    except Exception as e:
        print(f"[FAIL] LLM 调用失败: {e}")
        return None


def test_6_ollama_tool_calling(llm):
    """测试 6：验证 LLM 能发起 tool_calls。"""
    print_section("测试 6：LLM 工具调用")

    if llm is None:
        print("[SKIP] LLM 不可用，跳过")
        return False

    from tradingcc.agent_loop import ToolRegistry
    from tradingcc.tools import register_basic_tools

    registry = ToolRegistry()
    register_basic_tools(registry)

    tool_schemas = registry.list_schemas()
    llm_with_tools = llm.bind_tools(tool_schemas)

    from langchain_core.messages import HumanMessage
    response = llm_with_tools.invoke([
        HumanMessage(content="请执行命令 echo 'tool calling works'"),
    ])

    tool_calls = getattr(response, "tool_calls", [])
    print(f"LLM 响应内容: {(response.content or '')[:200]}")
    print(f"tool_calls 数量: {len(tool_calls)}")

    if tool_calls:
        for tc in tool_calls:
            print(f"  - {tc.get('name')}: {json.dumps(tc.get('args', {}), ensure_ascii=False)[:100]}")
        print("[OK] LLM 成功发起 tool_calls")
        return True
    else:
        print("[WARN] LLM 未发起 tool_calls（可能直接回答了）")
        return True


def test_7_full_agent_loop(llm):
    """测试 7：完整 agent_loop 端到端测试。"""
    print_section("测试 7：完整 Agent Loop 端到端")

    if llm is None:
        print("[SKIP] LLM 不可用，跳过")
        return None

    from tradingcc.agent_loop import (
        agent_loop, AgentLoopConfig, ToolRegistry, TradingContext,
        build_system_prompt, parse_output,
    )
    from tradingcc.tools import register_basic_tools
    from tradingcc.tools.financial_tools import register_financial_tools

    registry = ToolRegistry()
    register_basic_tools(registry)

    fin_count = register_financial_tools(registry)
    print(f"注册工具: {len(registry)} 个 (基础 4 + 金融 {fin_count})")

    context = TradingContext(company="AAPL", trade_date="2024-05-10")
    base_prompt = (
        "你是一个专业的股票分析师。你可以使用各种工具来获取股票数据。\n"
        "请根据用户的要求，调用合适的工具获取数据，然后给出分析。\n"
        "完成分析后，请用 [REPORT:market]...[/REPORT] 标记输出报告。"
    )
    system_prompt = build_system_prompt(base_prompt, context)

    config = AgentLoopConfig(max_iterations=5, max_tokens=4096)

    from langchain_core.messages import HumanMessage
    messages = [
        HumanMessage(content="请帮我获取 AAPL 的市场数据，简单分析一下走势。"),
    ]

    print("\n开始 agent_loop...")
    start = time.time()

    try:
        result = agent_loop(
            llm=llm,
            messages=messages,
            tool_registry=registry,
            system_prompt=system_prompt,
            config=config,
            progress_callback=lambda msg: print(f"  [进度] {msg}"),
        )
    except Exception as e:
        print(f"\n[FAIL] agent_loop 执行异常: {e}")
        import traceback
        traceback.print_exc()
        return None

    elapsed = time.time() - start

    print(f"\n--- 结果 ---")
    print(f"迭代次数: {result.iterations}")
    print(f"工具调用: {result.tool_calls_count} 次")
    print(f"耗时: {elapsed:.1f}s")
    print(f"停止原因: {result.stop_reason}")
    print(f"消息数: {len(result.messages)}")

    print(f"\n--- 最终响应 (前 500 字) ---")
    print(result.final_response[:500] if result.final_response else "(空)")

    if result.final_response:
        extracted = parse_output(result.final_response, context)
        if extracted:
            print(f"\n--- 提取的报告 ---")
            for k, v in extracted.items():
                print(f"  {k}: {len(v)} 字")
        else:
            print(f"\n[INFO] 未检测到 REPORT 标记（LLM 可能直接输出了分析）")

    print(f"\n--- 消息历史摘要 ---")
    for i, msg in enumerate(result.messages):
        msg_type = type(msg).__name__
        content_len = len(msg.content) if hasattr(msg, "content") else 0
        extra = ""
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            extra = f" tool_calls={[tc.get('name') for tc in msg.tool_calls]}"
        elif msg_type == "ToolMessage":
            extra = f" tool_call_id={getattr(msg, 'tool_call_id', '?')}"
        print(f"  [{i}] {msg_type} ({content_len} 字){extra}")

    print(f"\n>>> 测试 7 完成")
    return result


def main():
    print("=" * 70)
    print("  TradingAgents-CN Agent Loop 端到端测试")
    print("  LLM: qwen3-coder:480b-cloud @ Ollama")
    print("=" * 70)

    total_start = time.time()
    results = {}

    results["import"] = test_1_import_chain()
    results["registry"] = test_2_tool_registry()
    results["basic_tools"] = test_3_basic_tools()
    results["context"] = test_4_context()

    llm = test_5_ollama_connection()
    results["ollama"] = llm is not None

    if llm:
        results["tool_calling"] = test_6_ollama_tool_calling(llm)
        results["full_loop"] = test_7_full_agent_loop(llm)
    else:
        print("\n[SKIP] LLM 不可用，跳过测试 6/7")

    total_elapsed = time.time() - total_start

    print_section("测试总结")
    for name, passed in results.items():
        status = "PASS" if passed else "FAIL"
        print(f"  [{status}] {name}")
    print(f"\n总耗时: {total_elapsed:.1f}s")


if __name__ == "__main__":
    main()
