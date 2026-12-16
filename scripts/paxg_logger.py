#!/usr/bin/env python3
"""Hourly logger for the PAXG carry paper test. Public data only, no API key, no orders.

Rules: docs/prereg_paxg_carry_2026-12-16.md (DRAFT until locked).
Usage: python3 scripts/paxg_logger.py OUTDIR
Appends one row to OUTDIR/paxg_log.csv. A failed fetch appends a row with `error` set,
so the uptime rule (P5) counts it as a miss.
"""
import csv
import datetime as dt
import os
import sys

import requests

FUT = "https://futures.kraken.com/derivatives/api"
SPOT = "https://api.kraken.com/0/public"
SYMBOL, PAIR = "PF_PAXGUSD", "PAXGUSD"
STAKE_USD = 10_000  # prereg section 3
FIELDS = [
    "ts", "perp_mark", "perp_bid", "perp_ask", "perp_vol24_usd", "perp_oi",
    "spot_bid", "spot_ask", "basis_pct",
    "perp_buy_bp", "perp_sell_bp", "spot_buy_bp", "spot_sell_bp", "thin",
    "funding_ts", "funding_rel", "error",
]


def fill_cost_bp(levels, mid, side):
    """Average price to fill STAKE_USD walking `levels` [(price, qty)], in bp vs mid.
    Returns None when the book cannot take the stake."""
    need, got_usd, got_qty = STAKE_USD, 0.0, 0.0
    for price, qty in levels:
        take = min(qty * price, need - got_usd)
        got_usd += take
        got_qty += take / price
        if got_usd >= need - 1e-9:
            avg = got_usd / got_qty
            return (avg - mid) / mid * 1e4 if side == "buy" else (mid - avg) / mid * 1e4
    return None


def fetch(outdir):
    row: dict = {k: "" for k in FIELDS}
    row["ts"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        tk = next(t for t in requests.get(f"{FUT}/v3/tickers", timeout=20).json()["tickers"]
                  if t["symbol"] == SYMBOL)
        ob = requests.get(f"{FUT}/v3/orderbook", params={"symbol": SYMBOL}, timeout=20).json()["orderBook"]
        sp = list(requests.get(f"{SPOT}/Depth", params={"pair": PAIR, "count": 100}, timeout=20)
                  .json()["result"].values())[0]
        fr = requests.get(f"{FUT}/v4/historicalfundingrates", params={"symbol": SYMBOL}, timeout=30).json()["rates"][-1]

        p_asks = sorted((float(p), float(q)) for p, q in ob["asks"])
        p_bids = sorted(((float(p), float(q)) for p, q in ob["bids"]), reverse=True)  # API lists bids ascending
        s_asks = [(float(a[0]), float(a[1])) for a in sp["asks"]]
        s_bids = [(float(b[0]), float(b[1])) for b in sp["bids"]]
        p_mid = (p_asks[0][0] + p_bids[0][0]) / 2
        s_mid = (s_asks[0][0] + s_bids[0][0]) / 2
        mark = float(tk["markPrice"])

        row.update(
            perp_mark=mark, perp_bid=p_bids[0][0], perp_ask=p_asks[0][0],
            perp_vol24_usd=tk.get("volumeQuote", ""), perp_oi=tk.get("openInterest", ""),
            spot_bid=s_bids[0][0], spot_ask=s_asks[0][0],
            basis_pct=round((s_mid - mark) / mark * 100, 4),
            funding_ts=fr["timestamp"], funding_rel=fr["relativeFundingRate"],
        )
        costs = {
            "perp_buy_bp": fill_cost_bp(p_asks, p_mid, "buy"),
            "perp_sell_bp": fill_cost_bp(p_bids, p_mid, "sell"),
            "spot_buy_bp": fill_cost_bp(s_asks, s_mid, "buy"),
            "spot_sell_bp": fill_cost_bp(s_bids, s_mid, "sell"),
        }
        row["thin"] = int(any(v is None for v in costs.values()))
        for k, v in costs.items():
            row[k] = "" if v is None else round(v, 2)
    except Exception as e:  # any failure is a missed hour, never a crash
        row["error"] = f"{type(e).__name__}: {e}"[:200]
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "paxg_log.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r = fetch(sys.argv[1])
    print({k: v for k, v in r.items() if v != ""})
    sys.exit(1 if r["error"] else 0)
