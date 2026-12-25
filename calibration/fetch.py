"""The one fetcher: fetch missing/stale series and publish them to shared data (§39).

Usage: python3 fetch.py. Live quotes reuse Manul's fetchers (imported read-only); only long
histories, which those do not provide, are fetched here. No consumer fetches on its own.
"""
import csv, datetime as dt, io, json, os, subprocess, sys, urllib.parse

import shared_data as sd

AGENT_DIR = os.path.expanduser("~/Obsidian/agent-knowledge/manul/market-agent")
UNIVERSE = "SPY QQQ XLK XLF XLE XLV XLI XLY XLP XLU XLB SMH GLD".split()
SYMBOLS = UNIVERSE + "TLT EDV HYG NVDA MSFT TSLA SPMO SOXL ANT BTC-USD ETH-USD ^GSPC".split()
FRED = {"BAMLH0A0HYM2": "percent", "ICSA": "claims", "DGS30": "percent", "BAA10Y": "percent",
        "UNRATE": "percent", "DRCCLACBS": "percent"}
ISM = {"employment": "ISM/employment/in", "nm-employment": "ISM/nm-employment/in",
       "nm-pmi": "ISM/nm-pmi/pm"}  # ISM/pmi/pm returns ~10, not a PMI: left out
OPTIONS = "SPY QQQ NVDA MSFT TLT EDV".split()
GAMMA = "SPX SPY QQQ NDX NVDA MSFT".split()
ERRORS = []


def curl(url, tries=3):
    for attempt in range(tries):
        try:
            return subprocess.run(["curl", "--http1.1", "-sS", "--fail", "-m", "60", "-A", "research-client", url],
                                  capture_output=True, text=True, check=True).stdout
        except subprocess.CalledProcessError:
            if attempt == tries - 1:
                raise


def bars(sym):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=1104537600&period2=%d&interval=1d&events=div,split" % (
        urllib.parse.quote(sym), int(dt.datetime.now().timestamp()))
    res = json.loads(curl(url))["chart"]["result"][0]
    q, adj = res["indicators"]["quote"][0], res["indicators"]["adjclose"][0]["adjclose"]
    off, today = res["meta"].get("gmtoffset", 0), dt.datetime.now(dt.timezone.utc).date().isoformat()
    out = []
    for i, t in enumerate(res["timestamp"]):
        o, c, a = q["open"][i], q["close"][i], adj[i]
        day = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat()
        if None not in (o, c, a) and day < today:  # never publish an unfinished bar
            out.append((day, {"o": round(o * a / c, 4), "c": round(a, 4)}))
    return out


def fred_history(sid):
    extra = "&cosd=2000-01-01" if sid in ("BAA10Y", "UNRATE", "DRCCLACBS") else ""
    rows = csv.reader(io.StringIO(curl("https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s%s" % (sid, extra))))
    next(rows)
    return [(d, float(v)) for d, v in rows if v not in ("", ".")]


def dbnomics(code):
    doc = json.loads(curl("https://api.db.nomics.world/v22/series/%s?observations=1" % code))["series"]["docs"][0]
    return [(p + "-01", float(v)) for p, v in zip(doc["period"], doc["value"]) if v not in (None, "NA")]


def run(name, ttl_hours, unit, source, method, fn):
    if sd.is_fresh(name, ttl_hours):
        return
    try:
        sd.publish(name, fn(), unit, source, method)
    except Exception as e:  # degraded: keep the last cached value and say so
        ERRORS.append("%s: fetch failed (%s); using cached values if any" % (name, type(e).__name__))


def histories():
    for s in SYMBOLS:
        run("px." + s, 20, "USD adjusted", "Yahoo v8 chart", "daily adjusted open/close", lambda: bars(s))
    for sid, unit in FRED.items():
        run("fred." + sid, 24, unit, "FRED fredgraph.csv " + sid, "official series, current vintage", lambda: fred_history(sid))
    for key, code in ISM.items():
        run("ism." + key, 24, "index", "DBnomics " + code, "third-party copy of ISM", lambda: dbnomics(code))


def registry_series():
    """Series named in the canonical registry.md."""
    sys.path.append(AGENT_DIR)
    import fetch_fixed_income as fi, fetch_options as fo, fetch_zerogex as fz
    try:
        par = fi.treasury_par()
        day = dt.datetime.strptime(par["curve_date"], "%d-%b-%y").date().isoformat() if "-" in par["curve_date"] else \
            dt.datetime.strptime(par["curve_date"], "%m/%d/%Y").date().isoformat()
        for tenor in ("2", "5", "10", "30"):
            sd.publish("ust_%sy" % tenor, [(day, par["BC_%sYEAR" % tenor])], "pct", "TreasuryXML", "direct")
    except Exception as e:
        ERRORS.append("Treasury par curve: %s %s" % (type(e).__name__, e))
    for name, sid, scale, unit in (("hy_oas", "BAMLH0A0HYM2", 100, "bp"), ("ig_oas", "BAMLC0A0CM", 100, "bp"),
                                   ("ccc_oas", "BAMLH0A3HYC", 100, "bp")):
        def one(sid=sid, scale=scale):  # curl: urllib stalls on FRED
            return [(d, round(v * scale, 3)) for d, v in fred_history(sid)[-10:]]
        run(name, 24, unit, "FRED " + sid, "direct", one)
    for r in sd.get("fred.ICSA")[-10:]:
        sd.publish("claims", [(r["asof"], r["value"])], "claims", "FRED ICSA", "direct")
    for name, sym, unit in (("dxy_close", "DX-Y.NYB", "index"), ("fdgrx_nav", "FDGRX", "USD")):
        run(name, 20, unit, "Yahoo", "unadjusted-equivalent close", lambda: [(d, v["c"]) for d, v in bars(sym)[-5:]])
    for s in OPTIONS:
        def chain(s=s):
            d = fo.fetch(s, 75)
            iv, bracket = fo.iv30(d)
            return [(d["market_date"], {"spot": d["spot"], "iv30": iv and round(iv, 4), "bracket": bracket})]
        run("options_" + s, 20, "summary", "Yahoo options", "iv30 summary; full chain not stored", chain)
    try:
        page = fz.parse_levels_page(fz.fetch(fz.LEVELS_URL))
    except Exception as e:
        page = {}
        ERRORS.append("ZeroGEX levels page: %s" % type(e).__name__)
    for s in GAMMA:
        try:
            level = page.get(s) or fz.parse_single_page(fz.fetch(fz.SINGLE_URL.format(sym=s.lower())))
            stamp = dt.datetime.strptime(" ".join(level["as_of"].replace(",", " ").split()[:3]), "%b %d %Y").date().isoformat()
            keep = {k: level.get(k) for k in ("spot", "flip", "call_wall", "put_wall", "net_gex_usd", "as_of")}
            keep.update(single_source=True, sanity_flag=fz.sanity_flag(level))
            sd.publish("gamma_" + s, [(stamp, keep)], "levels", "ZeroGEX", "single vendor print; flip not counted (§23)")
        except Exception as e:
            ERRORS.append("gamma_%s: unavailable (%s)" % (s, type(e).__name__))


if __name__ == "__main__":
    histories()
    registry_series()
    print("\n".join(ERRORS) or "ok")
