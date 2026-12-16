#!/usr/bin/env python3
"""Verdict script of the PAXG carry paper test. Rules: docs/prereg_paxg_carry_2026-12-16.md (LOCKED).
Reads the hourly log paxg_log.csv written by paxg_logger.py. It changes no rule.

  python3 scripts/paxg_verdict.py --selftest        offline, synthetic logs with hand-computed answers
  python3 scripts/paxg_verdict.py LOG.csv [--now ISO]   stop-rule view; the five pass rules only on or after 2027-03-17

Definitions (all from the locked prereg; the three choices the prereg left open are marked "choice"):
  entry row   first good row at or after 2026-12-17T00:05Z, and within 24 h of it (else INCONCLUSIVE)
  end row     last good row at or before entry + 90 days (2027-03-17T00:05Z), and within 24 h of it
  qty         notional / spot mid of the entry row
  funding     sum over distinct funding rows with funding time >= the entry row time of funding_rel x qty x perp_mark
  basis PnL   qty x (spot mid - spot mid at entry) + qty x (perp mark at entry - perp mark)   [at mids and marks, no book cost]
  carry       (funding + basis PnL at the end row) x 365 / days between the entry row and the end row
  one_time    fees and conversion (entry 40+5+50 bp, exit 40+5 bp of the notional) + book cost of the entry row
              (spot_buy_bp + perp_sell_bp) + book cost of the end row (spot_sell_bp + perp_buy_bp), in dollars
  net ROI     (carry - one_time) / capital
  P1  net ROI >= benchmark + 2.0 points          P2  largest |spot mid - perp mark| / mark <= 1.0%
  P3  mean over rows of the four-leg book cost (spot buy + sell + perp buy + sell, bp) <= 30 bp     [choice: "mean" = over all good rows]
  P4  largest drawdown of cumulative (funding + basis PnL) from a start of 0 <= 1.5% of notional
  P5  good rows / expected hourly rows from the entry to the end row >= 95%     [choice: an error row is a missing row]
  A blank cost field (book too thin) counts as 100 bp and is flagged                                     [choice: the prereg says 100 bp]
Stop rules (prereg section 7): P4 breached; perp 24 h volume below $0.2M on 14 days in a row (first row of each UTC day);
annualized funding below the benchmark in two 30-day windows in a row (from the entry row); a gap above 72 h = restart.
"""
import csv
import datetime as dt
import sys

UTC = dt.timezone.utc
ENTRY = dt.datetime(2026, 12, 17, 0, 5, tzinfo=UTC)
DUE = ENTRY + dt.timedelta(days=90)
P = dict(notional=10_000.0, capital=11_000.0, spot_fee_bp=40.0, perp_fee_bp=5.0, conv_bp=50.0, thin_bp=100.0,
         bench=0.04275, margin=0.02, basis_max=1.0, cost_max_bp=30.0, dd_max=0.015, uptime_min=0.95,
         vol_min=200_000.0, vol_days=14, gap_hours=72, win_days=30)
EPS = 1e-9


def _f(x, default=None):
    return float(x) if x not in ("", None) else default


def load(path):
    """paxg_log.csv -> rows sorted by time, one row per timestamp (the first wins)."""
    seen, out = set(), []
    for r in csv.DictReader(open(path)):
        ts = dt.datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if ts in seen:
            continue
        seen.add(ts)
        row = dict(ts=ts, error=r["error"])
        if not r["error"]:
            legs = [_f(r[k]) for k in ("spot_buy_bp", "spot_sell_bp", "perp_buy_bp", "perp_sell_bp")]
            row.update(
                perp_mark=float(r["perp_mark"]), perp_bid=float(r["perp_bid"]), perp_ask=float(r["perp_ask"]),
                perp_vol24_usd=float(r["perp_vol24_usd"]), spot_bid=float(r["spot_bid"]), spot_ask=float(r["spot_ask"]),
                spot_buy_bp=legs[0], spot_sell_bp=legs[1], perp_buy_bp=legs[2], perp_sell_bp=legs[3],
                funding_dt=dt.datetime.strptime(r["funding_ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC), funding_rel=float(r["funding_rel"]))
        out.append(row)
    return sorted(out, key=lambda x: x["ts"])


def _legs(r, p):
    """Four leg costs in bp; a blank (too thin) leg counts as thin_bp. Returns (buy_spot, sell_spot, buy_perp, sell_perp, any_thin)."""
    v = [r[k] for k in ("spot_buy_bp", "spot_sell_bp", "perp_buy_bp", "perp_sell_bp")]
    thin = any(x is None for x in v)
    return [p["thin_bp"] if x is None else x for x in v] + [thin]


def analyze(rows, now, p=P, entry=ENTRY, due=DUE):
    """Returns dict(status, stops, final, rules). `now` decides whether the five rules may be shown."""
    day, hour = dt.timedelta(days=1), dt.timedelta(hours=1)
    inwin = [r for r in rows if entry <= r["ts"] <= due]
    good = [r for r in inwin if not r["error"]]
    out: dict = dict(status="RUNNING", stops={}, final=False, rules=None, notes=[])
    if not good or good[0]["ts"] - entry > day:
        out["status"] = "INCONCLUSIVE" if now >= entry + day else "WAITING"
        out["notes"].append("no entry row within 24 h of the entry time")
        return out
    first = good[0]
    qty = p["notional"] / ((first["spot_bid"] + first["spot_ask"]) / 2)
    mid0, mark0 = (first["spot_bid"] + first["spot_ask"]) / 2, first["perp_mark"]
    fund_cum, seen, series, fund_events = 0.0, set(), [], []
    peak = dd = 0.0
    for r in good:
        if r["funding_dt"] >= first["ts"] and r["funding_dt"] not in seen:
            seen.add(r["funding_dt"])
            inc = r["funding_rel"] * qty * r["perp_mark"]
            fund_cum += inc
            fund_events.append((r["funding_dt"], inc))
        basis = qty * (((r["spot_bid"] + r["spot_ask"]) / 2) - mid0) + qty * (mark0 - r["perp_mark"])
        cum = fund_cum + basis
        peak, dd = max(peak, cum), max(dd, peak - cum)
        series.append((r, cum, basis))
    last = good[-1]
    # stop rules
    gaps = [(b["ts"] - a["ts"]) for a, b in zip(good, good[1:])] + [min(now, due) - last["ts"]]
    restart = max(gaps) > dt.timedelta(hours=p["gap_hours"])
    stop_dd = dd > p["dd_max"] * p["notional"] + EPS
    by_day, streak, worst = {}, 0, 0
    for r in good:
        by_day.setdefault(r["ts"].date(), r["perp_vol24_usd"])
    prev = None
    for d_ in sorted(by_day):
        low = by_day[d_] < p["vol_min"]
        streak = streak + 1 if (low and (prev is None or d_ - prev == dt.timedelta(days=1))) else (1 if low else 0)
        worst, prev = max(worst, streak), d_
    stop_vol = worst >= p["vol_days"]
    lows, k = [], 0
    while first["ts"] + dt.timedelta(days=p["win_days"] * (k + 1)) <= last["ts"]:
        a, b = first["ts"] + dt.timedelta(days=p["win_days"] * k), first["ts"] + dt.timedelta(days=p["win_days"] * (k + 1))
        f = sum(x for t, x in fund_events if a <= t < b)
        lows.append(f / p["notional"] * 365 / p["win_days"] < p["bench"])
        k += 1
    stop_fund = any(a and b for a, b in zip(lows, lows[1:]))
    out["stops"] = dict(drawdown_usd=dd, drawdown_stop=stop_dd, vol_low_streak_days=worst, vol_stop=stop_vol,
                        funding_window_lows=lows, funding_stop=stop_fund, longest_gap_hours=max(gaps).total_seconds() / 3600, restart=restart)
    if restart:
        out["status"] = "RESTART"
        return out
    if stop_dd or stop_vol or stop_fund:
        out["status"] = "FAIL (stop rule)"
        return out
    if now < due:
        return out
    # the end of the test: the five rules
    if due - last["ts"] > day:
        out["status"] = "INCONCLUSIVE"
        out["notes"].append("no end row within 24 h of the due time")
        return out
    days = (last["ts"] - first["ts"]).total_seconds() / 86400
    basis_end = series[-1][2]
    carry = (fund_cum + basis_end) * 365 / days
    n, fees = p["notional"], p["notional"]
    one_time = (n * (p["spot_fee_bp"] + p["perp_fee_bp"] + p["conv_bp"]) + n * (p["spot_fee_bp"] + p["perp_fee_bp"])) / 1e4
    fl, ll = _legs(first, p), _legs(last, p)
    one_time += n * (fl[0] + fl[3] + ll[1] + ll[2]) / 1e4
    roi = (carry - one_time) / p["capital"]
    max_basis = max(abs(((r["spot_bid"] + r["spot_ask"]) / 2 - r["perp_mark"]) / r["perp_mark"]) * 100 for r in good)
    costs = [sum(_legs(r, p)[:4]) for r in good]
    mean_cost = sum(costs) / len(costs)
    expected = int((last["ts"] - first["ts"]) / hour) + 1
    uptime = len(good) / expected
    rules = dict(
        P1=(roi >= p["bench"] + p["margin"] - 1e-12, roi), P2=(max_basis <= p["basis_max"] + EPS, max_basis),
        P3=(mean_cost <= p["cost_max_bp"] + EPS, mean_cost), P4=(dd <= p["dd_max"] * n + EPS, dd),
        P5=(uptime >= p["uptime_min"] - 1e-12, uptime))
    out.update(final=True, rules=rules, carry=carry, one_time=one_time, days=days, funding=fund_cum, basis_pnl=basis_end,
               thin_rows=sum(1 for r in good if _legs(r, p)[4]))
    out["status"] = "PASS" if all(v[0] for v in rules.values()) else "FAIL"
    return out


# ---------------------------------------------------------------- selftest
def _gen(r_fn=lambda i: 1e-5, hours=90 * 24 + 1, spot=100.0, mark_fn=lambda i: 100.0, spot_fn=None, legs=(5.0, 5.0, 5.0, 5.0),
         vol_fn=lambda i: 4e5, drop=lambda i: False, err=lambda i: False, spread=0.01):
    """One row per hour from the entry time. spot mid 100, mark 100, funding r_fn(i) an hour, legs = (spot buy, spot sell, perp buy, perp sell) bp."""
    rows = []
    for i in range(hours):
        ts = ENTRY + dt.timedelta(hours=i)
        if drop(i):
            continue
        if err(i):
            rows.append(dict(ts=ts, error="RuntimeError: api down"))
            continue
        m = spot_fn(i) if spot_fn else spot
        mk = mark_fn(i)
        rows.append(dict(ts=ts, error="", perp_mark=mk, perp_bid=mk - spread, perp_ask=mk + spread, perp_vol24_usd=vol_fn(i),
                         spot_bid=m - spread, spot_ask=m + spread, spot_buy_bp=legs[0], spot_sell_bp=legs[1], perp_buy_bp=legs[2],
                         perp_sell_bp=legs[3], funding_dt=ts.replace(minute=0), funding_rel=r_fn(i)))
    return rows


def selftest():
    import os
    import tempfile
    END = DUE + dt.timedelta(hours=1)
    # 1. hand-computed run: 2160 funding events x r x $10,000; one-time = fees 140 + book 10 + 10
    for carry_pct, ok in ((0.0937, True), (0.08, False)):
        F = carry_pct * 10_000 * 90 / 365
        r = F / (2160 * 10_000)
        a = analyze(_gen(r_fn=lambda i, r=r: r), END)
        assert a["final"] and abs(a["funding"] - F) < 1e-6 and abs(a["days"] - 90.0) < 1e-12, (a["funding"], F)
        assert abs(a["one_time"] - 160.0) < 1e-9 and abs(a["carry"] - carry_pct * 10_000) < 1e-6
        want = (carry_pct * 10_000 - 160.0) / 11_000
        assert abs(a["rules"]["P1"][1] - want) < 1e-9 and a["rules"]["P1"][0] is ok, (carry_pct, a["rules"]["P1"])
    # 1b. the margin: 6.275% = 4.275% + 2.0 is the line. ROI just under it fails, just over it passes
    for roi_t, ok in ((0.06274, False), (0.06276, True)):
        F = (roi_t * 11_000 + 160.0) * 90 / 365
        a = analyze(_gen(r_fn=lambda i, F=F: F / (2160 * 10_000)), END)
        assert a["rules"]["P1"][0] is ok and abs(a["rules"]["P1"][1] - roi_t) < 1e-9, roi_t
    # 2. P2 basis: a 1.0% gap passes, 1.1% fails (spot mid 101.0 / 101.1 against a mark of 100)
    for spot, ok in ((101.0, True), (101.1, False), (99.0, True), (98.9, False)):
        a = analyze(_gen(spot_fn=lambda i, s=spot: s if i == 500 else 100.0), END)
        assert a["rules"]["P2"][0] is ok and abs(a["rules"]["P2"][1] - abs(spot - 100.0)) < 1e-9, (spot, a["rules"]["P2"])
    # 3. P3 cost: four legs of 7.5 bp = 30 bp passes, 7.6 bp = 30.4 fails; a blank leg counts as 100 bp
    for leg, ok in ((7.5, True), (7.6, False)):
        a = analyze(_gen(legs=(leg,) * 4), END)
        assert a["rules"]["P3"][0] is ok and abs(a["rules"]["P3"][1] - 4 * leg) < 1e-9, (leg, a["rules"]["P3"])
    thin = _gen()
    thin[100]["spot_buy_bp"] = None
    a = analyze(thin, END)
    assert a["thin_rows"] == 1 and abs(a["rules"]["P3"][1] - (20 + (100 - 5) / len(thin))) < 1e-9
    # 3b. asymmetric legs (spot buy 1, spot sell 2, perp buy 4, perp sell 8 bp): entry book cost 1 + 8 = 9 bp, exit 2 + 4 = 6 bp
    a = analyze(_gen(legs=(1.0, 2.0, 4.0, 8.0)), END)
    assert abs(a["one_time"] - (140.0 + 10_000 * 15 / 1e4)) < 1e-9 and abs(a["rules"]["P3"][1] - 15.0) < 1e-9, a["one_time"]
    # 3c. entry row legs (1, 2, 4, 8) and end row legs (10, 20, 40, 80): book cost = (1 + 8) + (20 + 40) = 69 bp = $69. The end row mark is 99: basis +$100
    g = _gen(mark_fn=lambda i: 99.0 if i == 90 * 24 else 100.0)
    g[0].update(spot_buy_bp=1.0, spot_sell_bp=2.0, perp_buy_bp=4.0, perp_sell_bp=8.0)
    g[-1].update(spot_buy_bp=10.0, spot_sell_bp=20.0, perp_buy_bp=40.0, perp_sell_bp=80.0)
    a = analyze(g, END)
    assert abs(a["one_time"] - (140.0 + 69.0)) < 1e-9 and abs(a["basis_pnl"] - 100.0) < 1e-9, (a["one_time"], a["basis_pnl"])
    assert abs(a["carry"] - (a["funding"] + 100.0) * 365 / 90) < 1e-9
    # 4. P4 drawdown: a perp mark up to 1.5% for 3 hours costs 100 x 1.5 = $150 (passes), 1.6% = $160 (stop rule fires)
    for up, status in ((1.5, None), (1.6, "FAIL (stop rule)")):
        a = analyze(_gen(mark_fn=lambda i, u=up: 100.0 + u if 600 <= i < 603 else 100.0), END)
        assert abs(a["stops"]["drawdown_usd"] - (100 * up - 1e-5 * 100 * (100 + up))) < 1e-6, a["stops"]["drawdown_usd"]   # loss less the one funding event paid at the new mark
        assert a["stops"]["drawdown_stop"] is (status is not None) and (a["status"] == status if status else a["status"] in ("PASS", "FAIL")), (up, a["status"])
    # 5. P5 uptime: 4% of rows missing passes, 6% fails; an error row counts as a missing row
    n = 90 * 24 + 1
    g25 = _gen(drop=lambda i: i % 25 == 3 and i > 0)
    a = analyze(g25, END)
    assert a["rules"]["P5"][0] is True and abs(a["rules"]["P5"][1] - len(g25) / n) < 1e-12, a["rules"]["P5"]
    g16 = _gen(err=lambda i: i % 16 == 3 and i > 0)
    a = analyze(g16, END)
    good16 = sum(1 for r in g16 if not r["error"])
    assert a["rules"]["P5"][0] is False and abs(a["rules"]["P5"][1] - good16 / n) < 1e-12, a["rules"]["P5"]
    # 6. stop rules. Volume below $0.2M on 14 days in a row stops; 13 days does not
    for days_low, stop in ((14, True), (13, False)):
        a = analyze(_gen(vol_fn=lambda i, d=days_low: 1e5 if 24 * 10 <= i < 24 * (10 + d) else 4e5), END)
        assert a["stops"]["vol_low_streak_days"] == days_low and a["stops"]["vol_stop"] is stop, (days_low, a["stops"])
    a = analyze(_gen(vol_fn=lambda i: 1e5 if (i % 24 == 0 and 240 <= i < 240 + 24 * 14) else 4e5), END)
    assert a["stops"]["vol_low_streak_days"] == 14 and a["stops"]["vol_stop"] is True          # only the 00:05 row of each day is low
    # 6b. two 30-day windows in a row below the benchmark stop; a single low window does not
    zero = lambda lo, hi: (lambda i: 0.0 if lo * 24 <= i < hi * 24 else 1.5e-5)
    a = analyze(_gen(r_fn=zero(30, 90)), END)
    assert a["stops"]["funding_window_lows"] == [False, True, True] and a["stops"]["funding_stop"] is True and a["status"] == "FAIL (stop rule)"
    r3 = 0.03 / 8760                                              # 3% a year: below the 4.275% benchmark, above half of it
    a = analyze(_gen(r_fn=lambda i: r3 if i >= 30 * 24 else 1.5e-5), END)
    assert a["stops"]["funding_window_lows"] == [False, True, True] and a["stops"]["funding_stop"] is True
    a = analyze(_gen(r_fn=zero(30, 60)), END)
    assert a["stops"]["funding_window_lows"] == [False, True, False] and a["stops"]["funding_stop"] is False
    # 6c. a gap above 72 h is a restart; 71 h is not
    a = analyze(_gen(drop=lambda i: 100 < i < 172), END)                  # 71 missing rows: a gap of 72 h between rows
    assert a["stops"]["longest_gap_hours"] == 72.0 and a["status"] != "RESTART"
    a = analyze(_gen(drop=lambda i: 100 < i < 173), END)                  # a gap of 73 h
    assert a["status"] == "RESTART" and a["stops"]["restart"] is True
    # 7. before the due time only the stop-rule view exists
    a = analyze(_gen(hours=24 * 20), ENTRY + dt.timedelta(days=20))
    assert a["final"] is False and a["rules"] is None and a["status"] == "RUNNING" and "drawdown_usd" in a["stops"]
    # 7b. one minute before the due time: no rules; at the due time: the rules
    full = _gen()
    assert analyze(full, DUE - dt.timedelta(minutes=1))["final"] is False and analyze(full, DUE - dt.timedelta(hours=5))["rules"] is None
    assert analyze(full, DUE)["final"] is True
    # 8. no entry row within 24 h is INCONCLUSIVE; before that time it is only WAITING
    late = [r for r in _gen() if r["ts"] >= ENTRY + dt.timedelta(hours=30)]
    assert analyze(late, END)["status"] == "INCONCLUSIVE" and analyze([], ENTRY + dt.timedelta(hours=2))["status"] == "WAITING"
    # 8b. no end row within 24 h of the due time is INCONCLUSIVE
    short = [r for r in _gen() if r["ts"] <= DUE - dt.timedelta(hours=30)]
    assert analyze(short, END)["status"] == "INCONCLUSIVE"
    # 9. rows before the entry time and after the due time are ignored; funding of the entry hour is not counted
    pre = [dict(ts=ENTRY - dt.timedelta(hours=3), error="", perp_mark=500.0, perp_bid=499.0, perp_ask=501.0, perp_vol24_usd=1.0, spot_bid=1.0, spot_ask=2.0,
                spot_buy_bp=1.0, spot_sell_bp=1.0, perp_buy_bp=1.0, perp_sell_bp=1.0, funding_dt=ENTRY - dt.timedelta(hours=3), funding_rel=9.0)]
    post = [dict(ts=DUE + dt.timedelta(hours=5), error="", perp_mark=9.0, perp_bid=8.0, perp_ask=10.0, perp_vol24_usd=1.0, spot_bid=1.0, spot_ask=2.0,
                 spot_buy_bp=1.0, spot_sell_bp=1.0, perp_buy_bp=1.0, perp_sell_bp=1.0, funding_dt=DUE + dt.timedelta(hours=5), funding_rel=9.0)]
    base = analyze(_gen(), END)
    mixed = analyze(pre + _gen() + post, END + dt.timedelta(days=1))
    assert abs(mixed["funding"] - base["funding"]) < 1e-9 and mixed["status"] == base["status"]
    # 10. the CSV loader: same columns as paxg_logger.py, an error row, a blank leg and a duplicate timestamp
    header = "ts,perp_mark,perp_bid,perp_ask,perp_vol24_usd,perp_oi,spot_bid,spot_ask,basis_pct,perp_buy_bp,perp_sell_bp,spot_buy_bp,spot_sell_bp,thin,funding_ts,funding_rel,error\\r\\n"
    body = ("2026-12-17T00:05:00Z,100.0,99.9,100.1,433992.0,347.3,99.8,100.2,0.0,2.5,4.7,1.8,1.7,0,2026-12-17T00:00:00Z,1.9e-05,\\r\\n"
            "2026-12-17T00:05:00Z,999.0,99.9,100.1,433992.0,347.3,99.8,100.2,0.0,2.5,4.7,1.8,1.7,0,2026-12-17T00:00:00Z,1.9e-05,\\r\\n"
            "2026-12-17T01:05:00Z,,,,,,,,,,,,,,,,RuntimeError: x\\r\\n"
            "2026-12-17T02:05:00Z,100.0,99.9,100.1,433992.0,347.3,99.8,100.2,0.0,2.5,4.7,,1.7,1,2026-12-17T02:00:00Z,1.9e-05,\\r\\n")
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    open(path, "w").write(header.replace("\\r\\n", "\r\n") + body.replace("\\r\\n", "\r\n"))
    ld = load(path)
    os.remove(path)
    assert len(ld) == 3 and ld[0]["perp_mark"] == 100.0 and ld[1]["error"] and ld[2]["spot_buy_bp"] is None and ld[2]["funding_rel"] == 1.9e-5
    assert ld[2]["funding_dt"] == dt.datetime(2026, 12, 17, 2, 0, tzinfo=UTC)
    print("selftest OK")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--selftest" in args:
        selftest()
        sys.exit(0)
    if not args:
        sys.exit(__doc__)
    now = dt.datetime.fromisoformat(args[args.index("--now") + 1].replace("Z", "+00:00")) if "--now" in args else dt.datetime.now(UTC)
    res = analyze(load(args[0]), now)
    print("status:", res["status"])
    for k, v in res["stops"].items():
        print(f"  {k}: {v}")
    for n_ in res["notes"]:
        print("  note:", n_)
    if res["final"]:
        for k, (ok, v) in res["rules"].items():
            print(f"  {k}: {'PASS' if ok else 'FAIL'}  {v}")
        print(f"  carry {res['carry']:.2f} one_time {res['one_time']:.2f} funding {res['funding']:.2f} basis_pnl {res['basis_pnl']:.2f} days {res['days']:.2f}")
    else:
        print("  (the five pass rules are shown only on or after 2027-03-17)")
