"""关闭梯子后重新测试三个数据源的连通性和数据返回。"""

import os
import sys
import json
import time
import urllib.request
import urllib.error

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT_DIR = os.path.dirname(PROJECT_ROOT)
ORIGINAL_PROJECT = os.path.join(PARENT_DIR, "TradingAgents-CN-main")

for p in [PROJECT_ROOT, PARENT_DIR, ORIGINAL_PROJECT]:
    if p not in sys.path:
        sys.path.insert(0, p)

from tradingcc.config import get_config
from tradingcc.main import bridge_data_sources_to_env

cfg = get_config()
bridge_data_sources_to_env(cfg)


# ── 1. Alpha Vantage: 12秒间隔，验证数据返回 ─────────────────

def test_alphavantage_with_interval():
    print("=" * 60)
    print("  1. Alpha Vantage: 12秒间隔请求测试")
    print("=" * 60)

    api_key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        print("[SKIP] ALPHA_VANTAGE_API_KEY 未配置\n")
        return

    symbols = ["AAPL", "MSFT", "GOOGL", "TSLA", "AMZN"]
    successes = 0
    rate_limited = 0

    for i, symbol in enumerate(symbols):
        t0 = time.time()
        try:
            url = (
                f"https://www.alphavantage.co/query?"
                f"function=GLOBAL_QUOTE&symbol={symbol}&apikey={api_key}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "TradingCC/0.3"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())

            latency = time.time() - t0

            if "Global Quote" in data and data["Global Quote"]:
                quote = data["Global Quote"]
                price = quote.get("05. price", "N/A")
                change = quote.get("09. change", "N/A")
                volume = quote.get("06. volume", "N/A")
                successes += 1
                print(f"  [{i+1}/{len(symbols)}] {symbol}  OK  {latency:.2f}s  "
                      f"价格=${price}  涨跌={change}  成交量={volume}")
            elif "Note" in data:
                rate_limited += 1
                print(f"  [{i+1}/{len(symbols)}] {symbol}  RATE LIMITED  {latency:.2f}s  {data['Note'][:100]}")
            elif "Information" in data:
                rate_limited += 1
                print(f"  [{i+1}/{len(symbols)}] {symbol}  INFO LIMIT  {latency:.2f}s  {data['Information'][:100]}")
            else:
                print(f"  [{i+1}/{len(symbols)}] {symbol}  UNEXPECTED  {latency:.2f}s  {str(data)[:150]}")
        except Exception as e:
            latency = time.time() - t0
            print(f"  [{i+1}/{len(symbols)}] {symbol}  ERROR  {latency:.2f}s  {e}")

        if i < len(symbols) - 1:
            print(f"         ... 等待 12 秒 ...")
            time.sleep(12)

    print(f"\n  结果: 成功={successes}/{len(symbols)}  限流={rate_limited}")
    print()


# ── 2. Tushare: 切换日期重新请求 ────────────────────────────

def test_tushare_with_dates():
    print("=" * 60)
    print("  2. Tushare: 切换日期请求测试")
    print("=" * 60)

    token = os.environ.get("TUSHARE_TOKEN", "")
    if not token or token.startswith("your_"):
        print("[SKIP] TUSHARE_TOKEN 未配置\n")
        return

    test_cases = [
        {"ts_code": "000001.SZ", "trade_date": "20250102", "desc": "平安银行 2025-01-02"},
        {"ts_code": "600519.SH", "trade_date": "20250102", "desc": "贵州茅台 2025-01-02"},
        {"ts_code": "000001.SZ", "trade_date": "20241220", "desc": "平安银行 2024-12-20"},
        {"ts_code": "600519.SH", "trade_date": "20241220", "desc": "贵州茅台 2024-12-20"},
        {"ts_code": "000001.SZ", "trade_date": "20250812", "desc": "平安银行 最近交易日"},
    ]

    url = "https://api.tushare.pro"

    for i, case in enumerate(test_cases):
        t0 = time.time()
        try:
            payload = json.dumps({
                "api_name": "daily",
                "token": token,
                "params": {"ts_code": case["ts_code"], "trade_date": case["trade_date"]},
                "fields": "ts_code,trade_date,open,high,low,close,vol,amount",
            }).encode()

            req = urllib.request.Request(
                url, data=payload,
                headers={"User-Agent": "TradingCC/0.3", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())

            latency = time.time() - t0

            if data.get("code") == 0 and data.get("data"):
                items = data["data"].get("items", [])
                fields = data["data"].get("fields", [])
                if items:
                    row = items[0]
                    field_map = dict(zip(fields, row))
                    print(f"  [{i+1}/{len(test_cases)}] {case['desc']}  OK  {latency:.2f}s")
                    print(f"         开={field_map.get('open','-')} 高={field_map.get('high','-')} "
                          f"低={field_map.get('low','-')} 收={field_map.get('close','-')} "
                          f"量={field_map.get('vol','-')} 额={field_map.get('amount','-')}")
                else:
                    print(f"  [{i+1}/{len(test_cases)}] {case['desc']}  OK但无数据  {latency:.2f}s  (该日期可能非交易日)")
            else:
                code = data.get("code", "?")
                msg = data.get("msg", "unknown")
                print(f"  [{i+1}/{len(test_cases)}] {case['desc']}  FAIL  {latency:.2f}s  code={code} msg={msg}")
        except Exception as e:
            latency = time.time() - t0
            print(f"  [{i+1}/{len(test_cases)}] {case['desc']}  ERROR  {latency:.2f}s  {e}")

        time.sleep(0.3)

    print()


# ── 3. AKShare: 重新检查可达性 ──────────────────────────────

def test_akshare_reachability():
    print("=" * 60)
    print("  3. AKShare: 可达性测试 (已关闭梯子)")
    print("=" * 60)

    try:
        import akshare as ak
    except ImportError:
        print("[SKIP] akshare 未安装\n")
        return

    # 测试 1: 东方财富实时行情
    print("  [1/3] stock_zh_a_spot_em (东方财富 A股实时行情)...")
    t0 = time.time()
    try:
        df = ak.stock_zh_a_spot_em()
        latency = time.time() - t0
        if df is not None and len(df) > 0:
            print(f"       OK  {latency:.2f}s  返回 {len(df)} 行")
            print(f"       列: {list(df.columns[:8])}...")
            print(f"       前3行:")
            print(df.head(3).to_string(index=False)[:300])
        else:
            print(f"       返回空  {latency:.2f}s")
    except Exception as e:
        latency = time.time() - t0
        print(f"       FAIL  {latency:.2f}s  {str(e)[:150]}")

    print()

    # 测试 2: 单只股票历史数据
    print("  [2/3] stock_zh_a_hist (平安银行日K线)...")
    t0 = time.time()
    try:
        df = ak.stock_zh_a_hist(symbol="000001", period="daily",
                                start_date="20250101", end_date="20250110",
                                adjust="qfq")
        latency = time.time() - t0
        if df is not None and len(df) > 0:
            print(f"       OK  {latency:.2f}s  返回 {len(df)} 行")
            print(df.to_string(index=False)[:300])
        else:
            print(f"       返回空  {latency:.2f}s")
    except Exception as e:
        latency = time.time() - t0
        print(f"       FAIL  {latency:.2f}s  {str(e)[:150]}")

    print()

    # 测试 3: 指数行情
    print("  [3/3] stock_zh_index_spot_em (主要指数实时行情)...")
    t0 = time.time()
    try:
        df = ak.stock_zh_index_spot_em()
        latency = time.time() - t0
        if df is not None and len(df) > 0:
            print(f"       OK  {latency:.2f}s  返回 {len(df)} 行")
            major = df[df["代码"].isin(["000001", "399001", "399006", "000300"])]
            if len(major) > 0:
                print("       主要指数:")
                print(major[["代码", "名称", "最新价", "涨跌幅"]].to_string(index=False)[:300])
        else:
            print(f"       返回空  {latency:.2f}s")
    except Exception as e:
        latency = time.time() - t0
        print(f"       FAIL  {latency:.2f}s  {str(e)[:150]}")

    print()


if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════╗")
    print("║   数据源重新测试 (关闭梯子后)                            ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()

    test_alphavantage_with_interval()
    test_tushare_with_dates()
    test_akshare_reachability()

    print("=" * 60)
    print("  全部测试完成")
    print("=" * 60)
