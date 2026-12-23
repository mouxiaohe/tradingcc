"""测试美股数据获取：Finnhub新闻/内部交易、Alpha Vantage基本面、统一新闻工具。"""

import os
import sys
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(PROJECT_ROOT)
ORIGINAL_PROJECT = os.path.join(PARENT_DIR, "TradingAgents-CN-main")

for p in [PROJECT_ROOT, PARENT_DIR, ORIGINAL_PROJECT]:
    if p not in sys.path:
        sys.path.insert(0, p)

from tradingcc.config import get_config
from tradingcc.main import bridge_data_sources_to_env

cfg = get_config()
bridged = bridge_data_sources_to_env(cfg)
print(f"[配置桥接] 注入: {bridged}")
print(f"FINNHUB_API_KEY = {os.environ.get('FINNHUB_API_KEY', '(未设置)')[:8]}****")
print(f"ALPHA_VANTAGE_API_KEY = {os.environ.get('ALPHA_VANTAGE_API_KEY', '(未设置)')[:8]}****")
print()

TICKER = "AAPL"
CURR_DATE = "2026-08-08"
results = {}


def run_test(name, fn):
    print(f"{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")
    start = time.time()
    try:
        ok, detail = fn()
        elapsed = time.time() - start
        tag = "[OK]" if ok else "[FAIL]"
        print(f"  {tag} ({elapsed:.1f}s) {detail}")
        results[name] = ok
    except Exception as e:
        elapsed = time.time() - start
        print(f"  [FAIL] ({elapsed:.1f}s) 异常: {e}")
        import traceback
        traceback.print_exc()
        results[name] = False
    print()


def test_finnhub_news():
    """Finnhub 在线 API - 公司新闻"""
    from tradingagents.dataflows.interface import get_finnhub_news
    result = get_finnhub_news(TICKER, CURR_DATE, 7)
    print(f"  返回长度: {len(result)} 字符")
    print(f"  前300字符: {result[:300]}")
    if len(result) > 50 and "错误" not in result[:20]:
        return True, f"获取到 {len(result)} 字符新闻数据"
    return False, f"数据过短或报错: {result[:100]}"


def test_finnhub_insider_sentiment():
    """Finnhub 在线 API - 内部人情绪"""
    from tradingagents.dataflows.interface import get_finnhub_company_insider_sentiment
    result = get_finnhub_company_insider_sentiment(TICKER, CURR_DATE, 30)
    result_str = str(result)
    print(f"  返回长度: {len(result_str)} 字符")
    print(f"  前300字符: {result_str[:300]}")
    if "错误" not in result_str[:30]:
        return True, f"获取到内部人情绪数据"
    return False, f"报错: {result_str[:100]}"


def test_finnhub_insider_transactions():
    """Finnhub 在线 API - 内部人交易"""
    from tradingagents.dataflows.interface import get_finnhub_company_insider_transactions
    result = get_finnhub_company_insider_transactions(TICKER, CURR_DATE, 30)
    result_str = str(result)
    print(f"  返回长度: {len(result_str)} 字符")
    print(f"  前300字符: {result_str[:300]}")
    if "错误" not in result_str[:30]:
        return True, f"获取到内部人交易数据"
    return False, f"报错: {result_str[:100]}"


def test_unified_news_us():
    """统一新闻工具 - 美股路径"""
    from tradingagents.agents.utils.agent_utils import Toolkit
    tk = Toolkit()
    method = tk.get_stock_news_unified
    if hasattr(method, "invoke"):
        result = method.invoke({"ticker": TICKER, "curr_date": CURR_DATE})
    else:
        result = method(ticker=TICKER, curr_date=CURR_DATE)
    result_str = str(result)
    print(f"  返回长度: {len(result_str)} 字符")
    print(f"  前500字符: {result_str[:500]}")
    if len(result_str) > 50:
        return True, f"统一新闻工具返回 {len(result_str)} 字符"
    return False, f"数据过短"


def test_data_source_priority():
    """美股数据源优先级读取"""
    try:
        from tradingagents.dataflows.data_source_manager import USDataSourceManager
        mgr = USDataSourceManager()
        priority = mgr._get_data_source_priority_order()
        names = [s.value for s in priority]
        print(f"  优先级顺序: {names}")
        if len(priority) > 0:
            return True, f"数据源优先级: {names}"
        return False, "优先级列表为空"
    except Exception as e:
        return False, f"异常: {e}"


if __name__ == "__main__":
    run_test("1. Finnhub 新闻 (在线API)", test_finnhub_news)
    run_test("2. Finnhub 内部人情绪 (在线API)", test_finnhub_insider_sentiment)
    run_test("3. Finnhub 内部人交易 (在线API)", test_finnhub_insider_transactions)
    run_test("4. 统一新闻工具 (美股路径)", test_unified_news_us)
    run_test("5. 美股数据源优先级", test_data_source_priority)

    print("=" * 60)
    print("  测试结果汇总")
    print("=" * 60)
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    for name, ok in results.items():
        print(f"  {'[OK]' if ok else '[FAIL]'} {name}")
    print(f"\n  通过: {passed}/{total}")
