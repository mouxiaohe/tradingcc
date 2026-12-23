"""测试 Finnhub 和 Alpha Vantage 数据源连通性。"""

import os
import sys
import json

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
print(f"[配置桥接] 注入: {bridged}\n")

print(f"TUSHARE_TOKEN = {os.environ.get('TUSHARE_TOKEN', '(未设置)')[:10]}...")
print(f"FINNHUB_API_KEY = {os.environ.get('FINNHUB_API_KEY', '(未设置)')}")
print(f"ALPHA_VANTAGE_API_KEY = {os.environ.get('ALPHA_VANTAGE_API_KEY', '(未设置)')}")
print()


def test_finnhub_direct():
    """直接调用 Finnhub REST API 测试连通性。"""
    print("=" * 60)
    print("  测试 1: Finnhub 直接 API 调用")
    print("=" * 60)

    api_key = os.environ.get("FINNHUB_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        print(f"[FAIL] FINNHUB_API_KEY 未配置或为占位符: '{api_key}'")
        return False

    import urllib.request
    import urllib.error

    url = f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={api_key}"
    print(f"  请求: GET {url[:60]}...token=****")

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TradingCC/0.3"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            print(f"  状态码: {resp.status}")
            print(f"  响应: {json.dumps(data, indent=2)[:500]}")

            if data.get("c", 0) > 0:
                print(f"[OK] Finnhub API 正常, AAPL 当前价: ${data['c']}")
                return True
            else:
                print(f"[WARN] Finnhub 返回了数据但价格为 0，可能非交易时间")
                return True
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        print(f"[FAIL] HTTP {e.code}: {e.reason}")
        print(f"  响应体: {body[:300]}")
        return False
    except Exception as e:
        print(f"[FAIL] 请求异常: {e}")
        return False


def test_alphavantage_direct():
    """直接调用 Alpha Vantage REST API 测试连通性。"""
    print()
    print("=" * 60)
    print("  测试 2: Alpha Vantage 直接 API 调用")
    print("=" * 60)

    api_key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        print(f"[FAIL] ALPHA_VANTAGE_API_KEY 未配置或为占位符: '{api_key}'")
        return False

    import urllib.request
    import urllib.error

    url = (
        f"https://www.alphavantage.co/query?"
        f"function=GLOBAL_QUOTE&symbol=AAPL&apikey={api_key}"
    )
    print(f"  请求: GET {url[:60]}...apikey=****")

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TradingCC/0.3"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            print(f"  状态码: {resp.status}")
            print(f"  响应: {json.dumps(data, indent=2)[:500]}")

            if "Global Quote" in data and data["Global Quote"]:
                quote = data["Global Quote"]
                price = quote.get("05. price", "N/A")
                print(f"[OK] Alpha Vantage API 正常, AAPL 价格: ${price}")
                return True
            elif "Note" in data:
                print(f"[FAIL] Alpha Vantage 频率限制: {data['Note'][:200]}")
                return False
            elif "Information" in data:
                print(f"[WARN] Alpha Vantage 提示: {data['Information'][:200]}")
                return False
            else:
                print(f"[WARN] Alpha Vantage 返回异常结构")
                return False
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        print(f"[FAIL] HTTP {e.code}: {e.reason}")
        print(f"  响应体: {body[:300]}")
        return False
    except Exception as e:
        print(f"[FAIL] 请求异常: {e}")
        return False


def test_finnhub_toolkit():
    """通过 Toolkit 调用 Finnhub 工具。"""
    print()
    print("=" * 60)
    print("  测试 3: Finnhub 通过 Toolkit 调用")
    print("=" * 60)

    try:
        from tradingagents.agents.utils.agent_utils import Toolkit
        tk = Toolkit()

        print("  调用 get_finnhub_company_insider_sentiment(AAPL, 2024-05-10)...")
        method = tk.get_finnhub_company_insider_sentiment
        if hasattr(method, "invoke"):
            result = method.invoke({"ticker": "AAPL", "curr_date": "2024-05-10"})
        else:
            result = method(ticker="AAPL", curr_date="2024-05-10")

        result_str = str(result)[:500]
        print(f"  结果: {result_str}")

        if result_str and len(result_str) > 20 and "error" not in result_str.lower()[:50]:
            print("[OK] Toolkit Finnhub 调用成功")
            return True
        else:
            print("[FAIL] Toolkit Finnhub 返回空或错误")
            return False
    except Exception as e:
        print(f"[FAIL] Toolkit Finnhub 调用异常: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_alphavantage_toolkit():
    """通过 Toolkit 测试 Alpha Vantage（通过基本面工具间接调用）。"""
    print()
    print("=" * 60)
    print("  测试 4: Alpha Vantage 通过 Toolkit 间接调用")
    print("=" * 60)

    try:
        from tradingagents.agents.utils.agent_utils import Toolkit
        tk = Toolkit()

        print("  调用 get_stock_fundamentals_unified(AAPL)...")
        method = tk.get_stock_fundamentals_unified
        if hasattr(method, "invoke"):
            result = method.invoke({"ticker": "AAPL"})
        else:
            result = method(ticker="AAPL")

        result_str = str(result)[:500]
        print(f"  结果: {result_str}")

        if result_str and len(result_str) > 20:
            print("[OK] Toolkit 基本面调用成功（可能走了 yfinance 备用路径）")
            return True
        else:
            print("[FAIL] Toolkit 基本面返回空")
            return False
    except Exception as e:
        print(f"[FAIL] Toolkit 基本面调用异常: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    results = {}
    results["finnhub_direct"] = test_finnhub_direct()
    results["alphavantage_direct"] = test_alphavantage_direct()
    results["finnhub_toolkit"] = test_finnhub_toolkit()
    results["alphavantage_toolkit"] = test_alphavantage_toolkit()

    print()
    print("=" * 60)
    print("  测试结果汇总")
    print("=" * 60)
    for name, passed in results.items():
        status = "PASS" if passed else "FAIL"
        icon = "[OK]" if passed else "[FAIL]"
        print(f"  {icon} {name}")
    print()
