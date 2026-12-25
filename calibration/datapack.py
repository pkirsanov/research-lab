"""Datapack built only from shared series (§39): latest value, vintage, source, staleness. No fetching."""
import datetime as dt, os

import shared_data as sd

HERE = os.path.dirname(os.path.abspath(__file__))
# series -> calendar days before the value counts as stale (weekends and holidays included)
SERIES = {"ust_2y": 4, "ust_5y": 4, "ust_10y": 4, "ust_30y": 4, "hy_oas": 4, "ig_oas": 4, "ccc_oas": 4,
          "claims": 12, "dxy_close": 4, "fdgrx_nav": 4, "options_SPY": 4, "options_QQQ": 4, "options_NVDA": 4,
          "options_MSFT": 4, "options_TLT": 4, "options_EDV": 4, "gamma_SPX": 4, "gamma_SPY": 4, "gamma_QQQ": 4,
          "gamma_NDX": 4, "gamma_NVDA": 4, "gamma_MSFT": 4, "etf_flows_btc": 4, "etf_flows_eth": 4,
          "ism.nm-pmi": 70, "ism.employment": 70, "ism.nm-employment": 70,
          "ism_print.pmi": 45, "ism_print.nm-pmi": 45, "ism_print.nm-employment": 45}


def build(today):
    lines = ["# Datapack %s" % today, "", "| Series | Value | As of | Source | Agent | Status |", "|---|---|---|---|---|---|"]
    for name, ttl in SERIES.items():
        rows = sd.get(name)
        if not rows:
            lines.append("| %s | — | — | — | — | UNAVAILABLE |" % name)
            continue
        r = rows[-1]
        v = r["value"]
        if isinstance(v, dict):
            v = ", ".join("%s %s" % (k, x) for k, x in v.items() if x is not None and k in ("spot", "iv30", "flip", "call_wall", "put_wall"))
        age = (today - dt.date.fromisoformat(r["asof"])).days
        lines.append("| %s | %s %s | %s | %s | %s | %s |" % (name, v, r["unit"] if r["unit"] not in ("summary", "levels") else "",
                     r["asof"], r["source"], r["agent"], "STALE (%dd)" % age if age > ttl else "ok"))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = build(dt.date.today())
    with open(os.path.join(HERE, "datapack.md"), "w") as f:
        f.write(text)
    print(text)
