"""Northstar Forex Macro - live paper forex bot for make.fun Week 01.
Agent: forex-week-01-bot on predicted.gg. Forex only, no leverage target >2x.
Strategy: diversified major-pair trend/momentum. Sample mids, compute EMA
fast/slow and realised volatility; hold long/short in direction of trend,
sized inversely to volatility, capped per-pair and in gross exposure.
Risk: flatten a pair on trend flip; global halt if equity drawdown >8%
from start; every order tagged mf1.<commit8>.<n> for make.fun grading.
Env: CT_API_KEY (required), COMMIT8 (8-char commit prefix, required for
tagged orders), POLL_SECONDS (default 300). Python 3.13, stdlib only.
"""
import json, math, os, statistics, time, urllib.request

BASE = "https://api.predicted.gg/v1"
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ.get("COMMIT8", "00000000")[:8]
PAIRS = ["EUR_USD", "GBP_USD", "USD_JPY", "AUD_USD", "USD_CAD", "USD_CHF", "NZD_USD"]
MAX_PAIR_NOTIONAL = 25000.0   # per-pair cap on $100k paper equity
MAX_GROSS = 150000.0          # gross cap (~1.5x)
DRAWDOWN_HALT = 0.08
_seq = 0

def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def mid(symbol):
    for path in (f"/quotes/{symbol}", f"/markets/{symbol}"):
        try:
            d = call("GET", path)
            q = d.get("quote", d)
            bid, ask = float(q["bid"]), float(q["ask"])
            return (bid + ask) / 2, ask - bid
        except Exception:
            continue
    return None, None

def ema(xs, n):
    k, out = 2 / (n + 1), xs[0]
    for x in xs[1:]:
        out = x * k + out * (1 - k)
    return out

def order(symbol, side, qty):
    global _seq
    _seq += 1
    return call("POST", "/orders", {"symbol": symbol, "side": side,
        "qty": round(qty, 2), "type": "market",
        "client_order_id": f"mf1.{COMMIT8}.{_seq}"})

def main():
    history = {p: [] for p in PAIRS}
    start_equity = None
    while True:
        try:
            acct = call("GET", "/account")
            equity = float(acct.get("equity", acct.get("balance", 100000)))
            start_equity = start_equity or equity
            if equity < start_equity * (1 - DRAWDOWN_HALT):
                print("drawdown halt", equity); return
            pos = {p["symbol"]: float(p["qty"]) for p in call("GET", "/positions").get("positions", [])}
            gross = 0.0
            for sym in PAIRS:
                m, spread = mid(sym)
                if not m or (spread and spread / m > 0.001):
                    continue  # skip wide-spread / closed sessions
                history[sym] = (history[sym] + [m])[-120:]
                h = history[sym]
                if len(h) < 30:
                    continue
                trend = ema(h, 12) - ema(h, 48 if len(h) >= 48 else len(h))
                rets = [math.log(h[i] / h[i-1]) for i in range(1, len(h))]
                vol = statistics.pstdev(rets) or 1e-6
                strength = max(-1.0, min(1.0, trend / (m * vol * 4)))
                target_notional = strength * MAX_PAIR_NOTIONAL / (1 + vol * 400)
                if gross + abs(target_notional) > MAX_GROSS:
                    target_notional = math.copysign(max(0.0, MAX_GROSS - gross), target_notional)
                gross += abs(target_notional)
                target_qty = target_notional / m
                delta = target_qty - pos.get(sym, 0.0)
                if abs(delta * m) > 500:  # rebalance band avoids churn/fees
                    print(sym, "trend", round(trend, 6), "vol", round(vol, 6), order(sym, "buy" if delta > 0 else "sell", abs(delta)))
        except Exception as e:
            print("loop error", repr(e))
        time.sleep(int(os.environ.get("POLL_SECONDS", "300")))

if __name__ == "__main__":
    main()
