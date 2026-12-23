"""数据源频率限制压力测试。

对每个数据源快速发送多次请求，检测何时触发速率限制。
测试结果帮助确定安全的调用间隔。
"""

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

RESULTS = {}


def _http_get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "TradingCC/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode())


def _http_get_raw(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "TradingCC/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode()


# ── Finnhub ──────────────────────────────────────────────────

def stress_test_finnhub(num_requests=15):
    """Finnhub 免费版限制: 60 次/分钟。"""
    print("=" * 60)
    print(f"  Finnhub 频率限制测试 (连续 {num_requests} 次请求)")
    print("  已知限制: 60 次/分钟 (免费版)")
    print("=" * 60)

    api_key = os.environ.get("FINNHUB_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        print("[SKIP] FINNHUB_API_KEY 未配置\n")
        return {"tested": False, "reason": "no key"}

    successes = 0
    rate_limited = 0
    errors = 0
    first_limit_at = None
    latencies = []

    for i in range(num_requests):
        t0 = time.time()
        try:
            status, data = _http_get_json(
                f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={api_key}"
            )
            latency = time.time() - t0
            latencies.append(latency)

            if status == 200 and data.get("c", 0) >= 0:
                successes += 1
                print(f"  [{i+1:2d}/{num_requests}] OK  {latency:.2f}s  AAPL=${data.get('c', 'N/A')}")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] UNEXPECTED  status={status}  data={str(data)[:100]}")
        except urllib.error.HTTPError as e:
            latency = time.time() - t0
            body = e.read().decode() if e.fp else ""
            if e.code == 429:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] 429 RATE LIMITED  {latency:.2f}s")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] HTTP {e.code}  {latency:.2f}s  {body[:100]}")
        except Exception as e:
            latency = time.time() - t0
            errors += 1
            print(f"  [{i+1:2d}/{num_requests}] ERROR  {latency:.2f}s  {e}")

        time.sleep(0.1)

    avg_lat = sum(latencies) / len(latencies) if latencies else 0
    print(f"\n  结果: 成功={successes}  限流={rate_limited}  错误={errors}  平均延迟={avg_lat:.2f}s")
    if first_limit_at:
        print(f"  第 {first_limit_at} 次请求首次触发限流")
    print()

    result = {
        "tested": True,
        "total": num_requests,
        "successes": successes,
        "rate_limited": rate_limited,
        "errors": errors,
        "first_limit_at": first_limit_at,
        "avg_latency": round(avg_lat, 3),
    }
    RESULTS["finnhub"] = result
    return result


# ── Alpha Vantage ────────────────────────────────────────────

def stress_test_alphavantage(num_requests=10):
    """Alpha Vantage 免费版限制: 25 次/天, 5 次/分钟。"""
    print("=" * 60)
    print(f"  Alpha Vantage 频率限制测试 (连续 {num_requests} 次请求)")
    print("  已知限制: 25 次/天, 5 次/分钟 (免费版)")
    print("=" * 60)

    api_key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    if not api_key or api_key.startswith("your_"):
        print("[SKIP] ALPHA_VANTAGE_API_KEY 未配置\n")
        return {"tested": False, "reason": "no key"}

    successes = 0
    rate_limited = 0
    errors = 0
    first_limit_at = None
    latencies = []

    for i in range(num_requests):
        t0 = time.time()
        try:
            status, data = _http_get_json(
                f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol=AAPL&apikey={api_key}"
            )
            latency = time.time() - t0
            latencies.append(latency)

            if "Global Quote" in data and data["Global Quote"]:
                successes += 1
                price = data["Global Quote"].get("05. price", "N/A")
                print(f"  [{i+1:2d}/{num_requests}] OK  {latency:.2f}s  AAPL=${price}")
            elif "Note" in data:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] RATE LIMITED  {latency:.2f}s  {data['Note'][:80]}")
            elif "Information" in data:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] INFO LIMIT  {latency:.2f}s  {data['Information'][:80]}")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] UNEXPECTED  {latency:.2f}s  {str(data)[:100]}")
        except urllib.error.HTTPError as e:
            latency = time.time() - t0
            body = e.read().decode() if e.fp else ""
            if e.code == 429:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] 429 RATE LIMITED  {latency:.2f}s")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] HTTP {e.code}  {latency:.2f}s  {body[:100]}")
        except Exception as e:
            latency = time.time() - t0
            errors += 1
            print(f"  [{i+1:2d}/{num_requests}] ERROR  {latency:.2f}s  {e}")

        time.sleep(0.1)

    avg_lat = sum(latencies) / len(latencies) if latencies else 0
    print(f"\n  结果: 成功={successes}  限流={rate_limited}  错误={errors}  平均延迟={avg_lat:.2f}s")
    if first_limit_at:
        print(f"  第 {first_limit_at} 次请求首次触发限流")
    print()

    result = {
        "tested": True,
        "total": num_requests,
        "successes": successes,
        "rate_limited": rate_limited,
        "errors": errors,
        "first_limit_at": first_limit_at,
        "avg_latency": round(avg_lat, 3),
    }
    RESULTS["alphavantage"] = result
    return result


# ── Tushare ──────────────────────────────────────────────────

def stress_test_tushare(num_requests=10):
    """Tushare 限制: 根据积分等级，普通用户约 100-500 次/分钟。"""
    print("=" * 60)
    print(f"  Tushare 频率限制测试 (连续 {num_requests} 次请求)")
    print("  已知限制: 按积分等级不同，约 100-500 次/分钟")
    print("=" * 60)

    token = os.environ.get("TUSHARE_TOKEN", "")
    if not token or token.startswith("your_"):
        print("[SKIP] TUSHARE_TOKEN 未配置\n")
        return {"tested": False, "reason": "no key"}

    successes = 0
    rate_limited = 0
    errors = 0
    first_limit_at = None
    latencies = []

    tushare_url = "https://api.tushare.pro"
    payload_template = {
        "api_name": "daily",
        "token": token,
        "params": {"ts_code": "000001.SZ", "trade_date": "20250101"},
        "fields": "ts_code,trade_date,open,high,low,close,vol",
    }

    for i in range(num_requests):
        t0 = time.time()
        try:
            payload = json.dumps(payload_template).encode()
            req = urllib.request.Request(
                tushare_url,
                data=payload,
                headers={
                    "User-Agent": "TradingCC/0.3",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())

            latency = time.time() - t0
            latencies.append(latency)

            if data.get("code") == 0 and data.get("data"):
                successes += 1
                rows = len(data["data"].get("items", []))
                print(f"  [{i+1:2d}/{num_requests}] OK  {latency:.2f}s  返回 {rows} 行数据")
            elif data.get("code") == -2001 or "频率" in str(data.get("msg", "")):
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] RATE LIMITED  {latency:.2f}s  {str(data.get('msg', ''))[:80]}")
            elif data.get("code") == -2003 or "权限" in str(data.get("msg", "")):
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] PERMISSION DENIED  {latency:.2f}s  {str(data.get('msg', ''))[:80]}")
            else:
                code = data.get("code", "?")
                msg = data.get("msg", "unknown")
                if code != 0:
                    errors += 1
                    print(f"  [{i+1:2d}/{num_requests}] API ERROR code={code}  {latency:.2f}s  {str(msg)[:80]}")
                else:
                    successes += 1
                    print(f"  [{i+1:2d}/{num_requests}] OK (empty)  {latency:.2f}s")
        except urllib.error.HTTPError as e:
            latency = time.time() - t0
            body = e.read().decode() if e.fp else ""
            if e.code == 429:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] 429 RATE LIMITED  {latency:.2f}s")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] HTTP {e.code}  {latency:.2f}s  {body[:100]}")
        except Exception as e:
            latency = time.time() - t0
            errors += 1
            print(f"  [{i+1:2d}/{num_requests}] ERROR  {latency:.2f}s  {e}")

        time.sleep(0.1)

    avg_lat = sum(latencies) / len(latencies) if latencies else 0
    print(f"\n  结果: 成功={successes}  限流={rate_limited}  错误={errors}  平均延迟={avg_lat:.2f}s")
    if first_limit_at:
        print(f"  第 {first_limit_at} 次请求首次触发限流")
    print()

    result = {
        "tested": True,
        "total": num_requests,
        "successes": successes,
        "rate_limited": rate_limited,
        "errors": errors,
        "first_limit_at": first_limit_at,
        "avg_latency": round(avg_lat, 3),
    }
    RESULTS["tushare"] = result
    return result


# ── AKShare (免费无 key) ────────────────────────────────────

def stress_test_akshare(num_requests=10):
    """AKShare 是免费库，但底层数据源可能有反爬。"""
    print("=" * 60)
    print(f"  AKShare 频率限制测试 (连续 {num_requests} 次请求)")
    print("  已知限制: 免费无 key，但底层网站可能有反爬机制")
    print("=" * 60)

    try:
        import akshare as ak
    except ImportError:
        print("[SKIP] akshare 未安装\n")
        return {"tested": False, "reason": "not installed"}

    successes = 0
    rate_limited = 0
    errors = 0
    first_limit_at = None
    latencies = []

    for i in range(num_requests):
        t0 = time.time()
        try:
            df = ak.stock_zh_a_spot_em()
            latency = time.time() - t0
            latencies.append(latency)
            rows = len(df) if df is not None else 0
            successes += 1
            print(f"  [{i+1:2d}/{num_requests}] OK  {latency:.2f}s  返回 {rows} 行")
        except Exception as e:
            latency = time.time() - t0
            err_msg = str(e)
            if "频率" in err_msg or "freq" in err_msg.lower() or "too many" in err_msg.lower():
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] RATE LIMITED  {latency:.2f}s  {err_msg[:80]}")
            elif "403" in err_msg or "429" in err_msg or "Forbidden" in err_msg:
                rate_limited += 1
                if first_limit_at is None:
                    first_limit_at = i + 1
                print(f"  [{i+1:2d}/{num_requests}] BLOCKED  {latency:.2f}s  {err_msg[:80]}")
            else:
                errors += 1
                print(f"  [{i+1:2d}/{num_requests}] ERROR  {latency:.2f}s  {err_msg[:80]}")

        time.sleep(0.2)

    avg_lat = sum(latencies) / len(latencies) if latencies else 0
    print(f"\n  结果: 成功={successes}  限流={rate_limited}  错误={errors}  平均延迟={avg_lat:.2f}s")
    if first_limit_at:
        print(f"  第 {first_limit_at} 次请求首次触发限流")
    print()

    result = {
        "tested": True,
        "total": num_requests,
        "successes": successes,
        "rate_limited": rate_limited,
        "errors": errors,
        "first_limit_at": first_limit_at,
        "avg_latency": round(avg_lat, 3),
    }
    RESULTS["akshare"] = result
    return result


# ── 汇总报告 ─────────────────────────────────────────────────

def print_summary():
    print("\n" + "=" * 60)
    print("  频率限制测试汇总报告")
    print("=" * 60)
    print(f"  {'数据源':<16} {'成功':>5} {'限流':>5} {'错误':>5} {'首次限流':>9} {'平均延迟':>9}  结论")
    print("  " + "-" * 76)

    for name, r in RESULTS.items():
        if not r.get("tested"):
            print(f"  {name:<16} {'--':>5} {'--':>5} {'--':>5} {'--':>9} {'--':>9}  跳过 ({r.get('reason', '')})")
            continue

        ok = r["successes"]
        rl = r["rate_limited"]
        err = r["errors"]
        first = r.get("first_limit_at")
        avg = r["avg_latency"]
        first_str = f"第{first}次" if first else "未触发"

        if rl == 0:
            verdict = "安全"
        elif first and first <= 3:
            verdict = "危险! 限制很严格"
        elif first and first <= 6:
            verdict = "注意! 限制较紧"
        else:
            verdict = "适度限制"

        print(f"  {name:<16} {ok:>5} {rl:>5} {err:>5} {first_str:>9} {avg:>8.2f}s  {verdict}")

    print()
    print("  建议安全调用间隔:")
    print("  ┌─────────────────┬──────────────────────────────────────┐")
    print("  │ Finnhub         │ >= 1 秒/次 (60次/分钟)             │")
    print("  │ Alpha Vantage   │ >= 12 秒/次 (5次/分钟, 25次/天)    │")
    print("  │ Tushare         │ >= 0.3 秒/次 (按积分等级不同)       │")
    print("  │ AKShare         │ >= 1 秒/次 (避免触发反爬)           │")
    print("  └─────────────────┴──────────────────────────────────────┘")
    print()


if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════╗")
    print("║       数据源频率限制压力测试 (Rate Limit Stress Test)    ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()

    stress_test_finnhub(num_requests=15)
    stress_test_alphavantage(num_requests=10)
    stress_test_tushare(num_requests=10)
    stress_test_akshare(num_requests=10)

    print_summary()
