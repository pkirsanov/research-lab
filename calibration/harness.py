"""Calibration harness v1.0.0. Fetch missing/stale -> publish to shared data -> compute from the cache.

Usage: python3 harness.py [--offline]   writes results.json. Rules: PREREGISTRATION.md.
"""
import bisect, csv, datetime as dt, glob, io, json, math, os, random, re, statistics as st, subprocess, sys, urllib.parse

import shared_data as sd

VERSION = "1.1.0"
RELABEL = os.path.join(sd.ROOT, "events", "relabel-flash-claude.jsonl")
HERE = os.path.dirname(os.path.abspath(__file__))
FLASH_LOG = os.path.expanduser("~/Obsidian/agent-knowledge/manul/goals/weekly-market-model-report/hidden_files/flash-moves/LOG.md")
UNIVERSE = "SPY QQQ XLK XLF XLE XLV XLI XLY XLP XLU XLB SMH GLD".split()
LOG_SYMBOLS = {"SPX": "^GSPC", "QQQ": "QQQ", "SPY": "SPY", "NVDA": "NVDA", "MSFT": "MSFT", "GLD": "GLD",
               "BTC": "BTC-USD", "ETH": "ETH-USD", "SPMO": "SPMO", "SOXL": "SOXL", "TSLA": "TSLA", "ANT": "ANT"}
FRED = {"BAMLH0A0HYM2": "percent", "ICSA": "claims", "DGS30": "percent",
        "BAA10Y": "percent", "UNRATE": "percent", "DRCCLACBS": "percent"}
ISM = {"employment": "ISM/employment/in", "nm-employment": "ISM/nm-employment/in"}
ERRORS = []
# Rows matching events.schema.json, published by any agent under its own vault folder.
EVENT_GLOB = os.path.expanduser("~/Obsidian/agent-knowledge/*/shared-data/events/flash*.jsonl")


def curl(url, tries=3):
    for attempt in range(tries - 1):
        try:
            return curl(url, 1)
        except subprocess.CalledProcessError:
            pass
    return subprocess.run(["curl", "--http1.1", "-sS", "--fail", "-m", "60", "-A", "research-client", url], capture_output=True, text=True, check=True).stdout


def fetch_yahoo(sym):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=1104537600&period2=%d&interval=1d&events=div,split" % (
        urllib.parse.quote(sym), int(dt.datetime.now().timestamp()))
    res = json.loads(curl(url))["chart"]["result"][0]
    q, adj = res["indicators"]["quote"][0], res["indicators"]["adjclose"][0]["adjclose"]
    off = res["meta"].get("gmtoffset", 0)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    obs = []
    for i, t in enumerate(res["timestamp"]):
        o, c, a = q["open"][i], q["close"][i], adj[i]
        day = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat()
        if None in (o, c, a) or day >= today:  # never publish an unfinished bar
            continue
        obs.append((day, {"o": round(o * a / c, 4), "c": round(a, 4)}))
    return obs


def refresh(offline):
    syms = sorted(set(UNIVERSE + ["TLT", "EDV", "HYG"] + list(LOG_SYMBOLS.values())))
    jobs = [("px." + s, lambda s=s: fetch_yahoo(s), "USD adjusted", "Yahoo v8 chart", "daily adjusted open/close", 20) for s in syms]
    for sid, unit in FRED.items():
        def f(sid=sid):
            rows = csv.reader(io.StringIO(curl("https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s%s" % (sid, "&cosd=2000-01-01" if sid in ("BAA10Y", "UNRATE", "DRCCLACBS") else ""))))
            next(rows)
            return [(d, float(v)) for d, v in rows if v not in ("", ".")]
        jobs.append(("fred." + sid, f, unit, "FRED fredgraph.csv " + sid, "official series, current vintage", 24))
    for key, code in ISM.items():
        def g(code=code):
            doc = json.loads(curl("https://api.db.nomics.world/v22/series/%s?observations=1" % code))["series"]["docs"][0]
            return [(p + "-01", float(v)) for p, v in zip(doc["period"], doc["value"]) if v not in (None, "NA")]
        jobs.append(("ism." + key, g, "index", "DBnomics " + code, "third-party copy of ISM", 24))
    for name, fn, unit, source, method, ttl in jobs:
        if offline or sd.is_fresh(name, ttl):
            continue
        try:
            sd.publish(name, fn(), unit, source, method)
        except Exception as e:  # degraded: keep last cached values and say so
            ERRORS.append("%s: fetch failed (%s); using cached values if any" % (name, type(e).__name__))


class Px:
    def __init__(self, sym):
        rows = sd.get("px." + sym)
        self.d = [r["asof"] for r in rows]
        self.o = [r["value"]["o"] for r in rows]
        self.c = [r["value"]["c"] for r in rows]

    def on_or_after(self, day):
        i = bisect.bisect_left(self.d, day)
        return i if i < len(self.d) else None


def boot(values, months, base=0.0, reps=2000):
    """Mean minus base with a month-clustered bootstrap 95% CI."""
    if not values:
        return {"n": 0, "months": 0}
    groups = {}
    for v, m in zip(values, months):
        groups.setdefault(m, []).append(v)
    g = list(groups.values())
    rng = random.Random(7)
    means = []
    for _ in range(reps):
        pick = [x for _ in g for x in g[rng.randrange(len(g))]]
        means.append(sum(pick) / len(pick))
    means.sort()
    mean = sum(values) / len(values)
    out = {"n": len(values), "months": len(g), "mean": mean, "excess": mean - base,
           "lo": means[int(reps * .025)] - base, "hi": means[int(reps * .975)] - base}
    if len(g) < 2:
        out["lo"] = out["hi"] = None
    return out


def q(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(p * len(s)))] if s else None


def gate(r):
    ok = r.get("n", 0) >= 15 and r.get("months", 0) >= 10 and r.get("lo") is not None
    if not ok:
        return "no rule: sample too small"
    return "passes" if r["lo"] > 0 else "no rule: CI includes 0 or is negative"


def retrace(px, i):
    move = px.c[i] - px.c[i - 1]
    out = {}
    for k in (1, 3):
        out[k] = (px.c[i] - px.c[i + k]) / move if i + k < len(px.c) and move else None
    return out


def hit(rt):
    if rt[1] is not None and rt[1] >= .5:
        return 1
    if rt[3] is None:
        return None  # window still open
    return 1 if rt[3] >= .75 else 0


def flash_baseline():
    cells = {}
    for s in UNIVERSE:
        px = Px(s)
        ret = [0] + [px.c[i] / px.c[i - 1] - 1 for i in range(1, len(px.c))]
        for i in range(21, len(px.c) - 3):
            if px.d[i] < "2006" or abs(ret[i]) < max(.015, 2.5 * st.pstdev(ret[i - 20:i])):
                continue
            rt = retrace(px, i)
            cells.setdefault("down" if ret[i] < 0 else "up", []).append((hit(rt), rt[1], rt[3], px.d[i][:7]))
    out = {}
    for side, ev in cells.items():
        months = [e[3] for e in ev]
        out[side] = dict(boot([e[0] for e in ev], months), median_r1=q([e[1] for e in ev], .5), median_r3=q([e[2] for e in ev], .5))
    return out


def wilson(k, n):
    if not n:
        return None, None
    z, p = 1.96, k / n
    d = 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - half, mid + half


def large_days(sym, since="2006"):
    px = Px(sym)
    ret = [0] + [px.c[i] / px.c[i - 1] - 1 for i in range(1, len(px.c))]
    for i in range(21, len(px.c) - 3):
        if px.d[i] >= since and abs(ret[i]) >= max(.015, 2.5 * st.pstdev(ret[i - 20:i])):
            yield px, i, ret[i]


def flow_down(events):
    ev = [e for e in events if e["cause"] == "FLOW" and e["move_pct"] < 0 and e["hit"] is not None]
    syms = sorted({e["symbol"] for e in ev})
    base = [hit(retrace(px, i)) for s in syms for px, i, r in large_days(LOG_SYMBOLS.get(s, s)) if r < 0]
    k, n = sum(e["hit"] for e in ev), len(ev)
    lo, hi = wilson(k, n)
    return {"n": n, "hits": k, "lo": lo, "hi": hi, "symbols": syms, "base_n": len(base), "base": sum(base) / len(base) if base else None}


def diff_ci(a, am, b, bm, stat, reps=1000):
    """stat(a) - stat(b) with months resampled jointly."""
    if not a or not b:
        return {"excess": None, "lo": None, "hi": None}
    by = {}
    for side, vals, months in ((0, a, am), (1, b, bm)):
        for v, m in zip(vals, months):
            by.setdefault(m, ([], []))[side].append(v)
    g, rng, out = list(by.values()), random.Random(13), []
    while len(out) < reps:
        pick = [g[rng.randrange(len(g))] for _ in g]
        x, y = [v for p in pick for v in p[0]], [v for p in pick for v in p[1]]
        if x and y:
            out.append(stat(x) - stat(y))
    out.sort()
    return {"excess": stat(a) - stat(b), "lo": out[int(reps * .025)], "hi": out[int(reps * .975)]}


def mean(v):
    return sum(v) / len(v)


def cvar10(v):
    s = sorted(v)
    return mean(s[:max(1, len(s) // 10)])


def tail(rows):
    """rows: (window return, drawdown, month)."""
    r, dd = [x[0] for x in rows], [x[1] for x in rows]
    return {"n": len(r), "mean": mean(r), "p10": q(r, .1), "cvar10": cvar10(r), "dd_med": q(dd, .5),
            "dd_p10": q(dd, .1), "dd5": sum(x <= -.05 for x in dd) / len(dd)}


def tail_diff(a, b):
    out = {}
    for name, col, fn in (("cvar10", 0, cvar10), ("mean", 0, mean), ("dd5", 1, lambda v: sum(x <= -.05 for x in v) / len(v))):
        out[name] = diff_ci([x[col] for x in a], [x[2] for x in a], [x[col] for x in b], [x[2] for x in b], fn)
    return out


def window(px, i, h):
    return (px.c[i + h] / px.c[i] - 1, min(0, min(px.c[i + 1:i + h + 1]) / px.c[i] - 1), px.d[i][:7])


def credit_proxy():
    hyg = Px("HYG")
    calm = {hyg.d[i]: hyg.c[i] / hyg.c[i - 1] - 1 for i in range(1, len(hyg.c))}
    cells = {"CALM": [], "STRESSED": []}
    for s in UNIVERSE:
        for px, i, r in large_days(s):
            h, y = hit(retrace(px, i)), calm.get(px.d[i])
            if r < 0 and y is not None and h is not None:
                kind = "CALM" if y > -.005 else "STRESSED" if y <= -.01 else None
                if kind:
                    cells[kind].append((h, px.d[i][:7]))
    out = {k: boot([x[0] for x in v], [x[1] for x in v]) for k, v in cells.items()}
    a, b = cells["CALM"], cells["STRESSED"]
    out["diff"] = diff_ci([x[0] for x in a], [x[1] for x in a], [x[0] for x in b], [x[1] for x in b], mean)
    return out


def tails():
    brk_ev, sig, base = {}, {}, {}
    spy = Px("SPY")
    posture = {spy.d[i]: "DEFENSIVE" if spy.c[i] < sma(spy.c, i, 200) else "BULLISH" for i in range(199, len(spy.c))}
    for s in UNIVERSE:
        px, last = Px(s), {"ANT": -99, "CONF": -99}
        ema = [px.c[0]]
        for x in px.c[1:]:
            ema.append(ema[-1] + (x - ema[-1]) * 2 / 21)
        for i in range(60, len(px.c) - 21):
            if px.d[i] < "2006":
                continue
            top = max(px.c[i - 50:i])
            kind = "CONF" if px.c[i] > top else "ANT" if px.c[i] >= .98 * top and px.c[i] > sma(px.c, i, 50) else None
            if kind:
                if i - last[kind] > 20:
                    for h in (10, 21):
                        brk_ev.setdefault((kind, h), []).append(window(px, i, h))
                last[kind] = i
        entry = False
        for i in range(182, len(px.c)):
            s9 = sma(px.c, i, 9)
            ok = px.d[i] >= "2006" and px.d[i] in posture and i + 10 < len(px.c)
            if ok:
                base.setdefault(posture[px.d[i]], []).append(window(px, i, 10))
            if not entry and min(px.o[i], px.c[i]) > s9:
                entry = True
                if ok:
                    s180 = sma(px.c, i, 180)
                    strong = s9 > sma(px.c, i - 2, 9) and ema[i] > ema[i - 2] and s180 > sma(px.c, i - 2, 180) and s9 > ema[i] > s180
                    for kind in ["Buy"] + (["Strong Buy"] if strong else []):
                        sig.setdefault((posture[px.d[i]], kind), []).append(window(px, i, 10))
            elif entry and px.c[i] < min(s9, ema[i]):
                entry = False
    out = {"breakout": {}, "bravo": {}}
    for h in (10, 21):
        out["breakout"][str(h)] = {"ANT": tail(brk_ev[("ANT", h)]), "CONF": tail(brk_ev[("CONF", h)]),
                                   "diff": tail_diff(brk_ev[("ANT", h)], brk_ev[("CONF", h)])}
    for (p, kind), v in sorted(sig.items()):
        out["bravo"]["%s|%s" % (p, kind)] = {"signal": tail(v), "base": tail(base[p]), "diff": tail_diff(v, base[p])}
    return out


def fred(s):
    rows = sd.get("fred." + s)
    return [r["asof"] for r in rows], [r["value"] for r in rows]


def as_of(dates, flags, lag):
    """Lookup: the latest flag knowable on a day."""
    known = [plus_days(d, lag) for d in dates]

    def f(day):
        i = bisect.bisect_right(known, day) - 1
        return bool(i >= 0 and flags[i])
    return f


def redesign():
    d, v = fred("ICSA")
    ma = [mean(v[max(0, i - 3):i + 1]) for i in range(len(v))]
    parts = [as_of(d, [i >= 26 and ma[i] >= 1.1 * min(ma[i - 25:i + 1]) for i in range(len(v))], 5)]
    d, v = fred("BAA10Y")
    parts.append(as_of(d, [i >= 126 and v[i] - min(v[i - 126:i]) >= .3 for i in range(len(v))], 1))
    d, v = fred("UNRATE")
    m3 = [mean(v[max(0, i - 2):i + 1]) for i in range(len(v))]
    parts.append(as_of(d, [i >= 14 and m3[i] - min(m3[i - 12:i]) >= .299 for i in range(len(v))], 35))
    d, v = fred("DRCCLACBS")
    parts.append(as_of(d, [i >= 4 and v[i] > v[i - 4] for i in range(len(v))], 140))
    if any(not fred(s)[0] for s in ("ICSA", "BAA10Y", "UNRATE", "DRCCLACBS", "DGS30")):
        return {"error": "a scoreboard series is missing; not tested"}
    spy = Px("SPY")
    score = {day: sum(p(day) for p in parts) for day in spy.d}
    days = sorted(score)
    det_on = [days[i] for i in range(1, len(days)) if score[days[i]] >= 2 > score[days[i - 1]]]
    y30 = triggers()["Y30"]
    det = lambda day: sum(p(day) for p in parts) >= 2
    groups = {"DET_ALONE": det_on, "Y30_DET": [x for x in y30 if det(x)], "Y30_NODET": [x for x in y30 if not det(x)]}
    out = {"score_now": score[days[-1]], "asof": days[-1], "cells": {}}
    for sym in ("TLT", "EDV"):
        px = Px(sym)
        for h in (21, 63, 126):
            allr = [px.c[i + h] / px.c[i] - 1 for i in range(len(px.c) - h)]
            got = {}
            for name, ds in groups.items():
                rows, last = [], -999
                for day in ds:
                    i = px.on_or_after(day)
                    if i is None or day < px.d[0] or i - last < 63:
                        continue
                    last = i
                    if i + h < len(px.c):
                        rows.append(window(px, i, h))
                got[name] = rows
                if rows:
                    r = [x[0] for x in rows]
                    cell = dict(tail(rows), **boot(r, [x[2] for x in rows], mean(allr)))
                    cell["gate"] = gate(cell)
                else:
                    cell = {"n": 0, "gate": "no rule: sample too small"}
                out["cells"]["%s|%s|%d" % (name, sym, h)] = cell
            a, b = got["Y30_DET"], got["DET_ALONE"]
            out["cells"]["diff|%s|%d" % (sym, h)] = diff_ci([x[0] for x in a], [x[2] for x in a], [x[0] for x in b], [x[2] for x in b], mean)
    return out


def parse_log(text):
    entries = []
    for block in re.split(r"^### ", text, flags=re.M)[1:]:
        head = block.split("\n", 1)[0]
        date = re.match(r"(\d{4}-\d{2}-\d{2})", head)
        cls = re.search(r"\*\*Classification:\*\*\s*\**(FLOW|ECONOMIC|MIXED|UNDECIDED)", block)
        if not date or not cls:
            continue
        follow = bool(re.search(r"follow-up|same episode|re-fire|correction|scoring|extension", head, re.I))
        entries.append((date.group(1), head, block, cls.group(1).replace("ECONOMIC", "FUNDAMENTAL"), follow))
    return entries


def flash_ledger():
    try:
        with open(FLASH_LOG) as f:
            entries = parse_log(f.read())
    except OSError:
        ERRORS.append("flash-moves LOG.md not readable; cause cells empty")
        return {"events": [], "cells": {}, "parsed": 0, "followups": 0, "unmatched": []}
    names = "|".join(LOG_SYMBOLS)
    events, unmatched, last = [], [], {}
    for day, head, block, cls, follow in entries:
        if follow:
            continue
        move = re.search(r"\*\*Move:\*\*(.*)", block)
        found = None
        for m in re.finditer(r"\b(%s)\b[^.;|]{0,30}?([+\-\u2212])(\d+(?:\.\d+)?)%%" % names, head + " ; " + (move.group(1) if move else "")):
            found = (m.group(1), -1 if m.group(2) != "+" else 1)
            break
        if not found:
            unmatched.append(day + " (no instrument and signed % found)")
            continue
        sym, sign = found
        px = Px(LOG_SYMBOLS[sym])
        i = px.on_or_after(day)
        if i is None or i < 1 or (px.c[i] / px.c[i - 1] - 1) * sign < .015:
            unmatched.append("%s %s (daily close does not reproduce a move of 1.5%% or more)" % (day, sym))
            continue
        if sym in last and i - last[sym] < 3:
            continue
        last[sym] = i
        rt = retrace(px, i)
        events.append({"date": px.d[i], "symbol": sym, "cause": cls, "move_pct": 100 * (px.c[i] / px.c[i - 1] - 1),
                       "r1": rt[1], "r3": rt[3], "hit": hit(rt)})
    pooled = 0
    seen = {(e["date"], e["symbol"]) for e in events}
    for path in sorted(glob.glob(EVENT_GLOB)):
        with open(path) as f:
            for line in f:
                try:
                    row = json.loads(line)
                    px = Px(LOG_SYMBOLS.get(row["symbol"], row["symbol"]))
                    i = px.on_or_after(row["date"])
                    if i is None or i < 1 or (px.d[i], row["symbol"]) in seen:
                        continue
                    seen.add((px.d[i], row["symbol"]))
                    rt = retrace(px, i)
                    events.append({"date": px.d[i], "symbol": row["symbol"], "cause": row["cause"], "r1": rt[1], "r3": rt[3],
                                   "move_pct": 100 * (px.c[i] / px.c[i - 1] - 1), "hit": hit(rt), "agent": row["agent"]})
                    pooled += 1
                except (ValueError, KeyError) as e:
                    ERRORS.append("bad event row in %s: %s" % (path, type(e).__name__))
    try:
        with open(RELABEL) as f:
            over = {(r["date"], r["symbol"]): r for r in map(json.loads, f)}
    except OSError:
        over = {}
        ERRORS.append("relabel file missing; log labels used")
    for e in events:
        r = over.get((e["date"], e["symbol"]))
        e["logged_cause"] = e["cause"]
        if r:
            e["cause"], e["reason"] = r["cause"], r["reason"]
    cells = {}
    for cause in ("FLOW", "FUNDAMENTAL", "MIXED", "UNDECIDED"):
        ev = [e for e in events if e["cause"] == cause]
        done = [e for e in ev if e["hit"] is not None]
        k, n = sum(e["hit"] for e in done), len(done)
        lo = hi = None
        if n:  # Wilson interval: too few months to cluster
            z, p = 1.96, k / n
            mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
            lo, hi = mid - half, mid + half
        cells[cause] = {"n": n, "open": len(ev) - n, "hits": k, "mean": k / n if n else None, "lo": lo, "hi": hi}
    return {"events": events, "cells": cells, "parsed": len(entries), "followups": sum(e[4] for e in entries), "unmatched": unmatched, "pooled_rows": pooled, "flow_down": flow_down(events)}


def sma(c, i, n):
    return sum(c[i - n + 1:i + 1]) / n


def breakout():
    ev = {"ANT": [], "CONF": []}
    for s in UNIVERSE:
        px, last = Px(s), {"ANT": -99, "CONF": -99}
        for i in range(60, len(px.c) - 21):
            if px.d[i] < "2006":
                continue
            top = max(px.c[i - 50:i])
            kind = "CONF" if px.c[i] > top else "ANT" if px.c[i] >= .98 * top and px.c[i] > sma(px.c, i, 50) else None
            if not kind:
                continue
            fresh, last[kind] = i - last[kind] > 20, i
            if not fresh:
                continue
            ev[kind].append({h: (px.c[i + h] / px.c[i] - 1, min(px.c[i + 1:i + h + 1]) / px.c[i] - 1) for h in (10, 21)} | {"m": px.d[i][:7]})
    out = {}
    for h in (10, 21):
        for k, v in ev.items():
            r = [e[h][0] for e in v]
            out["%s_%d" % (k, h)] = dict(boot(r, [e["m"] for e in v]), p10=q(r, .1), worst_close_med=q([e[h][1] for e in v], .5),
                                         hit=sum(x > 0 for x in r) / len(r) if r else None)
        # difference ANT - CONF, months resampled jointly
        by = {}
        for k, v in ev.items():
            for e in v:
                by.setdefault(e["m"], {"ANT": [], "CONF": []})[k].append(e[h][0])
        g, rng, diffs = list(by.values()), random.Random(11), []
        for _ in range(2000):
            pick = [g[rng.randrange(len(g))] for _ in g]
            a, c = [x for p in pick for x in p["ANT"]], [x for p in pick for x in p["CONF"]]
            diffs.append(sum(a) / len(a) - sum(c) / len(c))
        diffs.sort()
        out["diff_%d" % h] = {"excess": out["ANT_%d" % h]["mean"] - out["CONF_%d" % h]["mean"], "lo": diffs[50], "hi": diffs[1949]}
    return out


def plus_days(day, n):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def triggers():
    def series(s):
        rows = sd.get("fred." + s)
        return [r["asof"] for r in rows], [r["value"] for r in rows]
    out = {}
    d, v = series("BAMLH0A0HYM2")
    for name, th in (("HY50", .5), ("HY100", 1.0)):
        out[name] = [plus_days(d[i], 1) for i in range(126, len(v))
                     if v[i] - min(v[i - 126:i]) >= th and not v[i - 1] - min(v[i - 127:i - 1]) >= th]
    d, v = series("ICSA")
    ma = [sum(v[max(0, i - 3):i + 1]) / 4 for i in range(len(v))]
    for name, th in (("C220", 220000), ("C240", 240000)):
        out[name] = [plus_days(d[i], 5) for i in range(4, len(v)) if ma[i] > th >= ma[i - 1]]
    d, v = series("DGS30")

    def rolled(i):
        window = v[i - 251:i + 1]
        top = max(window)
        return top in v[i - 20:i + 1] and top - v[i] >= .2
    ism = []
    for key in ISM:
        rows = sd.get("ism." + key)
        x = [r["value"] for r in rows]
        ism += [plus_days(rows[i]["asof"], 35) for i in range(1, len(x)) if x[i] < 48 <= x[i - 1]]
    out["ISM48"] = sorted(ism)
    out["Y30"] = [plus_days(d[i], 1) for i in range(272, len(v)) if rolled(i) and not rolled(i - 1)]
    return out


def duration():
    trig, out = triggers(), {}
    for sym in ("TLT", "EDV"):
        px = Px(sym)
        for h in (21, 63, 126):
            allr = [px.c[i + h] / px.c[i] - 1 for i in range(len(px.c) - h)]
            base = sum(allr) / len(allr)
            for name, days in trig.items():
                idx, last = [], -999
                for day in days:
                    i = px.on_or_after(day)
                    # skip triggers that predate the price history
                    if i is None or day < px.d[0] or i - last < 63:
                        continue
                    last = i
                    idx.append(i)
                done = [i for i in idx if i + h < len(px.c)]
                r = [px.c[i + h] / px.c[i] - 1 for i in done]
                res = boot(r, [px.d[i][:7] for i in done], base)
                res.update(base=base, open=len(idx) - len(done), worst=min(r) if r else None, median=q(r, .5),
                           hit=sum(x > 0 for x in r) / len(r) if r else None,
                           first=px.d[done[0]] if done else None, last=px.d[done[-1]] if done else None)
                out["%s|%s|%d" % (name, sym, h)] = res
    return out


def bravo():
    spy = Px("SPY")
    posture = {spy.d[i]: "DEFENSIVE" if spy.c[i] < sma(spy.c, i, 200) else "BULLISH" for i in range(199, len(spy.c))}
    base, sig, trades = {}, {}, {}
    for s in UNIVERSE:
        px = Px(s)
        ema = [px.c[0]]
        for x in px.c[1:]:
            ema.append(ema[-1] + (x - ema[-1]) * 2 / 21)
        entry = None
        for i in range(182, len(px.c)):
            day = px.d[i]
            if day < "2006" or day not in posture:
                continue
            p, s9 = posture[day], sma(px.c, i, 9)
            fwd = px.c[i + 10] / px.c[i] - 1 if i + 10 < len(px.c) else None
            if fwd is not None:
                base.setdefault(p, []).append(fwd)
            if entry is None and min(px.o[i], px.c[i]) > s9:
                entry = (i, p)
                s180 = sma(px.c, i, 180)
                strong = s9 > sma(px.c, i - 2, 9) and ema[i] > ema[i - 2] and s180 > sma(px.c, i - 2, 180) and s9 > ema[i] > s180
                if fwd is not None:
                    for kind in ["Buy"] + (["Strong Buy"] if strong else []):
                        sig.setdefault((p, kind), []).append((fwd, day[:7]))
            elif entry is not None and px.c[i] < min(s9, ema[i]):
                trades.setdefault(entry[1], []).append(px.c[i] / px.c[entry[0]] - 1)
                entry = None
    out = {}
    for (p, kind), v in sorted(sig.items()):
        r = [x[0] for x in v]
        res = boot(r, [x[1] for x in v], sum(base[p]) / len(base[p]))
        res.update(base=sum(base[p]) / len(base[p]), p10=q(r, .1), base_p10=q(base[p], .1), hit=sum(x > 0 for x in r) / len(r))
        out["%s|%s" % (p, kind)] = res
    exits = {p: {"n": len(v), "mean": sum(v) / len(v), "win": sum(x > 0 for x in v) / len(v), "p10": q(v, .1)} for p, v in trades.items()}
    return {"signals": out, "exits": exits, "posture_now": posture[spy.d[-1]], "posture_asof": spy.d[-1]}


def main():
    refresh("--offline" in sys.argv)
    coverage = {}
    for f in sorted(os.listdir(os.path.join(sd.ROOT, "series"))):
        rows = sd.get(f[:-6])
        if rows and not f.startswith("calib."):
            coverage[f[:-6]] = {"n": len(rows), "first": rows[0]["asof"], "last": rows[-1]["asof"], "source": rows[-1]["source"],
                                "fetched_at": max(r["fetched_at"] for r in rows)}
    result = {"version": VERSION, "computed_at": sd.now(), "flash_baseline": flash_baseline(), "flash_ledger": flash_ledger(),
              "breakout": breakout(), "duration": duration(), "credit_proxy": credit_proxy(), "tails": tails(), "redesign": redesign(), "bravo": bravo(), "series": coverage, "errors": ERRORS}
    for d in result["duration"].values():
        d["gate"] = gate(d)
    for d in result["bravo"]["signals"].values():
        d["gate"] = gate(d)
    day = result["computed_at"][:10]
    method = "harness %s; PREREGISTRATION.md" % VERSION
    for name, value in (("calib.flash_baseline", result["flash_baseline"]), ("calib.flash_cause", result["flash_ledger"]["cells"]),
                        ("calib.breakout", result["breakout"]), ("calib.duration", result["duration"]), ("calib.bravo", result["bravo"]["signals"]), ("calib.credit_proxy", result["credit_proxy"]),
                        ("calib.tails", result["tails"]), ("calib.redesign", result["redesign"])):
        sd.publish(name, [(day, value)], "stats", "derived from shared-data series", method)
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(result, f, indent=1)
    return result


if __name__ == "__main__":
    main()
