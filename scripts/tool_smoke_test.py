"""冒烟测试：逐个调用已注册工具，检查哪些能实际执行成功。"""
import logging
import sys
import threading

logging.disable(logging.CRITICAL)

from tradingcc.agent_loop.tool import ToolRegistry
from tradingcc.tools import register_all_tools, register_todo_tool

registry = ToolRegistry()
register_all_tools(registry)
register_todo_tool(registry)

CASES = {
    "get_stock_market_data_unified": dict(ticker="AAPL", start_date="2026-08-01", end_date="2026-08-28"),
    "get_stock_sentiment_unified": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_stock_news_unified": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_stock_fundamentals_unified": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_YFin_data": dict(symbol="AAPL", start_date="2026-08-01", end_date="2026-08-28"),
    "get_stockstats_indicators_report": dict(symbol="AAPL", indicator="rsi", curr_date="2026-08-28"),
    "get_finnhub_company_insider_sentiment": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_finnhub_company_insider_transactions": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_google_news": dict(query="AAPL stock", curr_date="2026-08-28"),
    "get_finnhub_news": dict(ticker="AAPL", start_date="2026-08-24", end_date="2026-08-28"),
    "get_reddit_news": dict(curr_date="2026-08-28"),
    "get_reddit_stock_info": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_stock_news_openai": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_global_news_openai": dict(curr_date="2026-08-28"),
    "get_realtime_stock_news": dict(ticker="AAPL", curr_date="2026-08-28"),
    "get_china_stock_data": dict(stock_code="000001", start_date="2026-08-01", end_date="2026-08-28"),
    "get_chinese_social_sentiment": dict(ticker="000001", curr_date="2026-08-28"),
    "get_china_market_overview": dict(curr_date="2026-08-28"),
}

TIMEOUT = 60

ok, fail, stub = [], [], []


def run_one(name, kwargs):
    try:
        result = {}
        tool = registry.get(name)

        def target():
            r = tool.run_safe(**kwargs)
            result["r"] = r

        th = threading.Thread(target=target, daemon=True)
        th.start()
        th.join(TIMEOUT)
        if th.is_alive():
            print(f"[TIMEOUT] {name}", flush=True)
            fail.append((name, "超时"))
            return
        r = result.get("r")
        if r is not None and r.error is None:
            out = (r.output or "")[:80].replace("\n", " ")
            if "不可用" in (r.output or "") or "已降级" in (r.output or ""):
                print(f"[STUB] {name} -> {out}", flush=True)
                stub.append(name)
            else:
                print(f"[OK]   {name} -> {out}", flush=True)
                ok.append(name)
        else:
            err = (r.error if r else "无结果")[:100].replace("\n", " ")
            print(f"[FAIL] {name} -> {err}", flush=True)
            fail.append((name, err))
    except Exception as e:
        print(f"[ERROR] {name} -> {e}", flush=True)
        fail.append((name, str(e)))


for name, kwargs in CASES.items():
    run_one(name, kwargs)

print("=" * 50)
print(f"注册工具总数: {len(registry)}")
print(f"真实可用(返回真实数据): {len(ok)}")
print(f"降级占位(硬编码提示): {len(stub)}")
print(f"失败/超时: {len(fail)}")
for n, e in fail:
    print(f"  - {n}: {e}")
print(f"降级工具: {stub}")
