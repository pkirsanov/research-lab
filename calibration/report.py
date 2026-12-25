"""results.json -> report.html. Charts reuse the canonical svg_charts.py (imported, not copied)."""
import html, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser("~/Obsidian/agent-knowledge/manul/goals/weekly-market-model-report/hidden_files/charts"))
sys.dont_write_bytecode = True  # never write into another agent's folder
import svg_charts as sc

R = json.load(open(os.path.join(HERE, "results.json")))

TERMS = {
    "CI": "95% confidence interval: the range the true value plausibly sits in. If it includes 0, the edge is not established.",
    "n": "Number of events in the cell. Fewer than 15 means no rule.",
    "FLOW": "Move classed as mechanical (positioning, forced selling or buying), no material news.",
    "FUNDAMENTAL": "Move classed as driven by material economic or company news.",
    "MIXED": "Real news trigger with flow-amplified size.",
    "UNDECIDED": "Evidence too thin to classify.",
    "REVERSE": "At least half the move retraced by the next close, or three quarters within 3 sessions.",
    "retrace": "Share of the move given back. 1.00 = fully reversed; negative = the move extended.",
    "ANT": "Anticipation entry: within 2% below the 50-day high, before any breakout. (Also a ticker in the flash log.)",
    "CONF": "Confirmation entry: first close above the prior 50-day high.",
    "HY OAS": "High-yield option-adjusted spread: extra yield of junk bonds over Treasuries. Widening = credit stress.",
    "TLT": "iShares 20+ year Treasury bond ETF.",
    "EDV": "Vanguard extended-duration (zero-coupon-like) Treasury ETF. More rate-sensitive than TLT.",
    "ISM": "Institute for Supply Management business survey.",
    "BK1": "Candidate bank-earnings squeeze model (report-requirements §28).",
    "J Bravo": "Moving-average swing signals: buy when the whole candle is above the 9-day average, sell below the lower of the 9 and 20-day.",
    "DEFENSIVE": "Posture stand-in: S&P 500 ETF below its 200-day average.",
    "BULLISH": "Posture stand-in: S&P 500 ETF at or above its 200-day average.",
    "p10": "10th percentile outcome: one in ten was worse than this.",
    "Y30": "30-year yield rollover: at least 0.20 points below a 252-day high set in the last 20 observations.",
    "HY50": "HY OAS 0.50 points above its 126-day low.",
    "HY100": "HY OAS 1.00 point above its 126-day low.",
    "C220": "4-week average jobless claims crossing above 220,000.",
    "C240": "4-week average jobless claims crossing above 240,000.",
    "ISM48": "ISM employment index (manufacturing or services) crossing below 48.",
    "Y30_PEAK": "§37 as written: 30-year yield at or above its 252-day high while the deterioration score is 2 or more.",
    "ISM47": "§37 as written: ISM employment below 47, or a headline index below 48 with credit spreads widening.",
    "CVaR10": "Average of the worst tenth of outcomes.",
    "DD5": "Share of cases that were down 5% or more at some close in the window.",
    "DET": "Deterioration on: at least 2 of claims, credit spread, unemployment and card delinquency are worsening.",
    "CALM": "Large down day on which the high-yield bond ETF fell less than 0.5%. A stand-in for mechanical selling.",
    "STRESSED": "Large down day on which the high-yield bond ETF fell 1% or more.",
    "SPY": "S&P 500 ETF.",
    "FRED": "Federal Reserve Bank of St. Louis economic data service.",
    "SHA-256": "File fingerprint used to confirm reviewers read the same version.",
    "sessions": "Trading days.",
    "excess": "Result minus the baseline for the same market and period.",
}
TERM_RE = re.compile(r"(?<![\w-])(" + "|".join(re.escape(k) for k in sorted(TERMS, key=len, reverse=True)) + r")(?![\w-])")


def balloons(doc):
    """Wrap every occurrence of a term in text nodes (not inside tags, SVG, style or script)."""
    out, skip = [], 0
    for part in re.split(r"(<[^>]+>)", doc):
        if part.startswith("<"):
            m = re.match(r"</?(svg|style|title|script)\b", part)
            if m:
                skip += -1 if part.startswith("</") else 1
        elif not skip:
            part = TERM_RE.sub(lambda m: '<span class="t" tabindex="0" data-tip="%s">%s</span>' % (html.escape(TERMS[m[1]]), m[1]), part)
        out.append(part)
    return "".join(out)


def theme(svg):
    for colour, var in ((sc.INK, "--ink"), (sc.MUTED, "--muted"), (sc.GRID_C, "--line"), (sc.AXIS_C, "--muted")):
        svg = svg.replace('"%s"' % colour, '"var(%s)"' % var)
    return svg.replace("<svg ", '<svg style="max-width:100%;height:auto" ', 1)


def pct(x, signed=True):
    return "n/a" if x is None else ("%+.1f%%" if signed else "%.0f%%") % (100 * x)


def rng(lo, hi, signed=True):
    return "n/a" if lo is None else "%s to %s" % (pct(lo, signed), pct(hi, signed))


def table(head, rows):
    return '<div class="scroll"><table><tr>%s</tr>%s</table></div>' % (
        "".join("<th>%s</th>" % h for h in head),
        "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows))


def bars(rows, title, lo, hi, fmt):
    return theme(sc.hbar_chart(rows, width=610, title=title, x_min=lo, x_max=hi, origin=0, value_fmt=fmt, label_w=200))


base, led, brk, dur, bra = R["flash_baseline"], R["flash_ledger"], R["breakout"], R["duration"], R["bravo"]
RED, GREEN, GREY = "#c62828", "#2e7d32", "#8a8a8a"

# flash
frows = [["All large %s moves (ETF universe)" % s, b["n"], pct(b["mean"], False), rng(b["lo"], b["hi"], False),
          "%.2f" % b["median_r1"], "%.2f" % b["median_r3"]] for s, b in (("down", base["down"]), ("up", base["up"]))]
fd, cp, tl, rd = led["flow_down"], R["credit_proxy"], R["tails"], R["redesign"]
crows = [[k, c["n"], pct(c["mean"], False), rng(c["lo"], c["hi"], False), "no rule" if c["n"] < 15 else "see CI"] for k, c in led["cells"].items()]
erows = [[e["date"], e["symbol"], e["cause"], "%+.1f%%" % e["move_pct"],
          "open" if e["r1"] is None else "%.2f" % e["r1"], "open" if e["r3"] is None else "%.2f" % e["r3"],
          {1: "yes", 0: "no", None: "open"}[e["hit"]]] for e in led["events"]]
fchart = bars([{"label": "All ETF down days (n=%d)" % base["down"]["n"], "value": 100 * base["down"]["mean"], "color": GREY},
               {"label": "FLOW down only (n=%d)" % fd["n"], "value": 100 * fd["hits"] / fd["n"], "color": "#ef6c00"},
               {"label": "Same names, all (n=%d)" % fd["base_n"], "value": 100 * fd["base"], "color": GREY},
               {"label": "FLOW, both ways (n=%d)" % led["cells"]["FLOW"]["n"], "value": 100 * led["cells"]["FLOW"]["mean"], "color": "#ef6c00"},
               {"label": "FUNDAMENTAL (n=%d)" % led["cells"]["FUNDAMENTAL"]["n"], "value": 100 * led["cells"]["FUNDAMENTAL"]["mean"], "color": "#1565c0"}],
              "REVERSE hit rate, %", 0, 100, "{:.0f}%")
xrow = [["FLOW down moves", fd["n"], pct(fd["hits"] / fd["n"], False), rng(fd["lo"], fd["hi"], False)],
        ["All large down days, same names (%s)" % ", ".join(fd["symbols"]), fd["base_n"], pct(fd["base"], False), ""],
        ["All large down days, ETF universe", base["down"]["n"], pct(base["down"]["mean"], False), rng(base["down"]["lo"], base["down"]["hi"], False)]]
prow = [[k, cp[k]["n"], pct(cp[k]["mean"], False), rng(cp[k]["lo"], cp[k]["hi"], False)] for k in ("CALM", "STRESSED")]


def tailrow(name, window_, t):
    return [name, window_, t["n"], pct(t["mean"]), pct(t["cvar10"]), pct(t["p10"]), pct(t["dd_med"]), pct(t["dd_p10"]), pct(t["dd5"], False)]


THEAD = ["Case", "Sessions", "n", "Mean", "CVaR10", "p10", "Median drawdown", "Worst-decile drawdown", "DD5"]
DHEAD = ["Difference", "CVaR10", "CI", "DD5 (negative is safer)", "CI", "Mean", "CI"]


def diffrow(name, d):
    return [name] + [x for k in ("cvar10", "dd5", "mean") for x in (pct(d[k]["excess"]), rng(d[k]["lo"], d[k]["hi"]))]


btail = [tailrow(k, h, v[k]) for h, v in tl["breakout"].items() for k in ("ANT", "CONF")]
bdiff = [diffrow("ANT minus CONF, %s sessions" % h, v["diff"]) for h, v in tl["breakout"].items()]
jtail, jdiff = [], []
for k, v in tl["bravo"].items():
    name = k.replace("|", " ")
    jtail += [tailrow(name, 10, v["signal"]), tailrow(name + ", all days", 10, v["base"])]
    jdiff.append(diffrow(name + " minus all days", v["diff"]))
rrows = []
for key, c in rd.get("cells", {}).items():
    name, sym, h = key.split("|")
    if name != "diff":
        rrows.append([name, sym, h, c["n"], pct(c.get("mean")), pct(c.get("excess")), rng(c.get("lo"), c.get("hi")), pct(c.get("cvar10")), pct(c.get("dd_med")), c["gate"]])
rdiff = [[k.split("|")[1], k.split("|")[2], pct(v["excess"]), rng(v["lo"], v["hi"])] for k, v in rd.get("cells", {}).items() if k.startswith("diff")]
RHEAD = ["Case", "ETF", "Sessions", "n", "Mean", "Excess", "CI of excess", "CVaR10", "Median drawdown", "Gate"]

# duration
keys = ["Y30", "Y30_PEAK", "HY50", "HY100", "C220", "C240", "ISM47", "ISM48"]
def drow(name, sym, h):
    d = dur["%s|%s|%d" % (name, sym, h)]
    return [name, sym, h, d["n"], d.get("open", 0), pct(d.get("mean")), pct(d.get("excess")), rng(d.get("lo"), d.get("hi")), pct(d.get("worst")), d["gate"]]
drows = sorted((drow(k, s, 63) for k in keys for s in ("TLT", "EDV")), key=lambda r: (r[6] == "n/a", float(r[6].rstrip("%")) if r[6] != "n/a" else 0))
other = [drow(k, s, h) for k in keys for s in ("TLT", "EDV") for h in (21, 126)]
dhead = ["Trigger", "ETF", "Sessions", "n", "Open", "Mean", "Excess", "CI of excess", "Worst", "Gate"]
dchart = bars([{"label": "%s TLT (n=%d)" % (k, dur[k + "|TLT|63"]["n"]), "value": 100 * dur[k + "|TLT|63"]["excess"],
                "color": RED if dur[k + "|TLT|63"]["excess"] < 0 else GREEN} for k in keys],
              "TLT 63-session excess return, percentage points", -10, 10, "{:+.1f}")

# breakout
brows = [[k.split("_")[0], k.split("_")[1], v["n"], pct(v["mean"]), rng(v["lo"], v["hi"]), pct(v["p10"]), pct(v["hit"], False)]
         for k, v in brk.items() if not k.startswith("diff")]
diffs = [["ANT minus CONF", h, pct(brk["diff_%d" % h]["excess"]), rng(brk["diff_%d" % h]["lo"], brk["diff_%d" % h]["hi"])] for h in (10, 21)]

# bravo
jrows = [[k.split("|")[0], k.split("|")[1], v["n"], pct(v["mean"]), pct(v["base"]), rng(v["lo"], v["hi"]), pct(v["p10"]), pct(v["base_p10"]), v["gate"]]
         for k, v in bra["signals"].items()]
xrows = [[p, v["n"], pct(v["mean"]), pct(v["win"], False), pct(v["p10"])] for p, v in bra["exits"].items()]

y = dur["Y30|TLT|63"]
n_cells = len(dur) + len(bra["signals"])

kpis = [("FLOW against FUNDAMENTAL", "%s v %s" % (pct(led["cells"]["FLOW"]["mean"], False), pct(led["cells"]["FUNDAMENTAL"]["mean"], False)), "n=%d and %d; no difference seen" % (led["cells"]["FLOW"]["n"], led["cells"]["FUNDAMENTAL"]["n"])),
        ("Credit-calm proxy", "%s v %s" % (pct(cp["CALM"]["mean"], False), pct(cp["STRESSED"]["mean"], False)), "calm v stressed down days"),
        ("Duration cells passing", "%d of %d" % (sum(d["gate"] == "passes" for d in dur.values()), len(dur)), "Y30, TLT, 63 sessions"),
        ("Redesign: Y30 with DET", "n=%d" % rd["cells"]["Y30_DET|TLT|63"]["n"], "below the 15 gate")]
inventory = [
    ["Daily bars", "fetch-bars.mjs (lab, site pipeline); fetch.py (Claude)", "2-way", "fetch.py for shared data; lab pipeline unchanged"],
    ["Options chains", "fetch_options.py (Manul, Yahoo); fetch-options.mjs (lab, CBOE)", "2-way", "fetch_options.py; CBOE as fallback"],
    ["Gamma", "fetch_zerogex.py (Manul)", "none", "fetch_zerogex.py"],
    ["Fixed income", "fetch_fixed_income.py (Manul); harness FRED pull (Claude)", "2-way", "fetch_fixed_income.py"],
    ["Heatmap", "market_heatmap.py (Manul); market-heatmap-lab.html (lab)", "2-way", "market_heatmap.py for reports; lab page for browsing"],
    ["Sector RRG", "sector_rrg.py (Manul, mirrors lab method); sector-research-lab (lab)", "2-way", "sector_rrg.py for reports"],
    ["SVG charts", "svg_charts.py, build_ticker_charts.py (Manul)", "none", "svg_charts.py after a theme fix"],
    ["Shared data", "shared_data.py (Manul). Claude writes through it into its own store", "none", "Manul's; Claude's client code removed"],
    ["Calibration", "calibration-rerun/study*.py (Manul, intraday and level studies); this harness (Claude)", "partial", "harness for pooled tests; study*.py stay as research"],
    ["Flash and review ledgers", "flash-moves/LOG.md, review-ledger.md (Manul); Hermes copy of LOG.md", "copy", "Manul's, plus events.schema.json rows"],
    ["Datapack builder", "datapack.py (Claude), reads shared series only", "unknown", "datapack.py unless Manul names another"],
]
order = [["1", "Fetch and publish through the canonical client (done for Claude)", "one data path"],
         ["2", "Manul reads Claude's store, or grants a write path into the canonical one", "today there are two stores"],
         ["3", "Manul's fetch scripts publish what they pull", "they write their own files today"],
         ["4", "Research-lab site pipeline publishes or stays separate (decide)", "it runs in CI without the vault"]]

gaps = [
    "Cause labels come from a reviewer that saw no outcomes, but the catalyst text was written by the original logger, whose wording can steer. Retrospective and crypto-heavy; cells are far below 15.",
    "Only %d of %d log entries became events: %d follow-ups skipped and others without a daily move of 1.5%% in the same direction. The §35 paper-track ledger has no pre-registered REVERSE/PERSIST calls for these." % (len(led["events"]), led["parsed"], led["followups"]),
    "HY OAS longer history: unavailable. The free FRED series starts 2023-12-26.",
    "ISM: history ends 2025-12 (services headline 2025-08); manufacturing headline history unavailable. Three Nov 2026 prints are transcribed from a log, not from ISM.",
    "ETF flows: three secondary, not-final prints only. Farside refused the request (HTTP 403).",
    "Gamma: single-vendor ZeroGEX prints for one session, so flips are not counted and there is no history.",
    "Options chains: Yahoo refused this Mac (HTTP 401). IG and CCC OAS: FRED did not respond. Claude's store has no values for them.",
    "BK1 and ANT unlocks: pre-registered, too few observations to test.",
    "Claims, unemployment, delinquency and spreads are current-vintage data, not first prints.",
    "The duration scoreboard stands BAA10Y in for IG OAS and omits IG OAS, ISM, BK1, spending and cut pricing. §37 invalidation rules are not modelled.",
    "Posture: §36 declares DEFENSIVE now. The 200-day stand-in reads %s, so posture cells describe the proxy, not the declared posture." % bra["posture_now"],
    "§40 DXY fade watch: only the daily close series exists; no test. §41 weekly digest of model changes: not built.",
]
sources = ["Yahoo v8 chart API (daily adjusted bars), fetched %s" % R["computed_at"],
           "FRED fredgraph.csv: BAMLH0A0HYM2, ICSA, DGS30, BAA10Y, UNRATE, DRCCLACBS",
           "DBnomics: ISM employment and nm-employment",
           "vault: manul flash-moves LOG.md and FRAMEWORK.md; report-requirements-35-41.md; market-agent/shared-data",
           "ZeroGEX free levels pages; Treasury par yield XML",
           "J Bravo rules: open-source TradingView scripts as transcribed in Manul's 2026-11-15 research; the author's own logic is closed"]

review = [["CAL-2026-12-25-v3", "drafted for Manul to post", "none", "none", "none", "NOT FINAL"]]

parts = []
P = parts.append
P("<h1>Calibration harness v%s results</h1><p class=m>Computed %s. Analysis only, not advice and never an order.</p>" % (R["version"], R["computed_at"]))
P("<h2>Downside first</h2><ul>"
  "<li><b>Do not expect a flow-labelled drop to bounce.</b> %d of %d FLOW down moves reversed; the sample cannot support a rule.</li>"
  "<li><b>Calm credit did not make a large down day safer to buy</b> (%s against %s REVERSE).</li>"
  "<li><b>Deterioration alone was no duration entry</b>: mean excess %s at 63 sessions for TLT, worst-tenth average %s.</li>"
  "<li><b>No entry or signal was safer by the registered tail measure (CVaR10).</b></li></ul>" % (
      fd["hits"], fd["n"], pct(cp["CALM"]["mean"], False), pct(cp["STRESSED"]["mean"], False),
      pct(rd["cells"]["DET_ALONE|TLT|63"]["excess"]), pct(rd["cells"]["DET_ALONE|TLT|63"]["cvar10"])))
P('<div class="kpis">%s</div>' % "".join('<div class="card"><div class="m">%s</div><div class="v">%s</div><div class="m">%s</div></div>' % k for k in kpis))
P("<h2>Flash reversal (§35)</h2>" + fchart + "<h3>Flow only against large down days</h3>" + table(["Case", "n", "Hit rate", "CI"], xrow)
  + "<h3>Credit-calm proxy, long history</h3>" + table(["Large down days", "n", "Hit rate", "CI"], prow)
  + "<p>Calm minus stressed: %s (CI %s). No difference.</p>" % (pct(cp["diff"]["excess"]), rng(cp["diff"]["lo"], cp["diff"]["hi"]))
  + "<h3>Both directions</h3>" + table(["Baseline", "n", "Hit rate", "CI", "Median retrace +1", "+3"], frows)
  + "<h3>Ledger, by cause</h3>" + table(["Cause", "n", "Hit rate", "CI (Wilson)", "Verdict"], crows)
  + "<details><summary>The %d ledger events</summary>%s</details>" % (len(erows), table(["Date", "Symbol", "Cause", "Move", "r1", "r3", "Hit"], erows))
  + "<p class=m>The ledger CI treats events as independent. They fall in two months and include related crypto legs, so the true range is wider.</p>")
P("<h2>Duration triggers (§37)</h2>" + dchart + "<p>63 sessions, worst excess first.</p>" + table(dhead, drows)
  + "<p><b>The one pass, Y30 into TLT, is a candidate and not a rule to size on.</b> n=%d over 20 years, excess %s (CI %s). It did not pass at 21 or 126 sessions, and with %d duration and J Bravo cells tested, about one chance pass is expected.</p>" % (y["n"], pct(y["excess"]), rng(y["lo"], y["hi"]), n_cells)
  + "<details><summary>21 and 126 sessions</summary>%s</details>" % table(dhead, other))
P("<h2>Duration redesign: 30Y rollover with deterioration (§37)</h2>"
  + "<p>DET score on %s: %d of 4.</p>" % (rd["asof"], rd["score_now"]) + table(RHEAD, [r for r in rrows if r[2] == "63"])
  + "<h3>Rollover with DET minus DET alone</h3>" + table(["ETF", "Sessions", "Mean difference", "CI"], rdiff)
  + "<p><b>Not established.</b> The difference includes 0 and n is below 15. Rollovers without deterioration did about as well, so the scoreboard has not shown it adds anything.</p>"
  + "<details><summary>21 and 126 sessions</summary>%s</details>" % table(RHEAD, [r for r in rrows if r[2] != "63"]))
P("<h2>Anticipation against confirmation (§35)</h2>" + table(["Entry", "Sessions", "n", "Mean", "CI", "p10", "Up"], brows) + table(["Difference", "Sessions", "Mean", "CI"], diffs)
  + "<h3>Tail and drawdown (§36, §41)</h3>" + table(THEAD, btail) + table(DHEAD, bdiff)
  + "<p>ANT had the worse tail at both horizons, but every difference includes 0.</p>")
P("<h2>J Bravo by posture (§36)</h2>" + table(["Posture", "Signal", "n", "Mean 10 sessions", "Baseline", "CI of excess", "p10", "Baseline p10", "Gate"], jrows)
  + "<h3>Buy-to-Sell round trips</h3>" + table(["Posture at entry", "n", "Mean", "Wins", "p10"], xrows)
  + "<h3>Tail and drawdown</h3>" + table(THEAD, jtail) + table(DHEAD, jdiff)
  + "<p>No signal passes on CVaR10. One secondary lead: BULLISH Strong Buy had fewer 5% drawdowns than all bullish days. It is not the registered measure, so no rule.</p>")
P("<h2>Script inventory and canonical choice</h2>" + table(["Job", "Exists today", "Overlap", "Proposed canonical"], inventory)
  + "<h3>Migration order</h3>" + table(["Step", "Change", "Why"], order))
P("<h2>Harness schema</h2>" + table(["Part", "Contract"], [
    ["Series record", "written by Manul's shared_data.py: value, unit, asof, fetched_at, source, method, agent, sha256; append-only"],
    ["Pooled event", "event_id, date, symbol, cause, call, logged_at, agent, source (events.schema.json)"],
    ["Rule gate", "n&ge;15, at least 10 distinct months, CI of excess above 0"],
    ["Falsifiers", "fixed in PREREGISTRATION.md before the first run"],
    ["Run", "python3 fetch.py, harness.py, report.py; datapack.py"]]))
P("<h2>Gaps and what could not be verified</h2><ul>%s</ul>" % "".join("<li>%s</li>" % g for g in gaps))
P("<h2>Sources</h2><ul>%s</ul>" % "".join("<li>%s</li>" % s for s in sources))
P("<h2>Review ledger (§34)</h2>" + table(["ID", "Submitted", "Feedback", "Disposition", "Verified", "Status"], review))

CSS = """:root{--bg:#f6f7f9;--card:#fff;--ink:#1a1a1a;--muted:#5f6670;--line:#dde1e6}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#111417;--card:#1a1f24;--ink:#e8eaed;--muted:#9aa3ad;--line:#2e353d}}
:root[data-theme=dark]{--bg:#111417;--card:#1a1f24;--ink:#e8eaed;--muted:#9aa3ad;--line:#2e353d}
body{background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:0 auto;padding:16px}
h1{font-size:1.5rem}h2{margin-top:2rem;border-bottom:1px solid var(--line)}.m{color:var(--muted);font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px}.v{font-size:1.7rem;font-weight:600}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0;background:var(--card)}th,td{border:1px solid var(--line);padding:4px 7px;text-align:left;vertical-align:top}
.t{border-bottom:1px dotted var(--muted);cursor:help}
.t:hover::after,.t:focus::after{content:attr(data-tip);position:fixed;left:16px;right:16px;bottom:16px;margin:auto;max-width:520px;background:var(--card);color:var(--ink);border:1px solid var(--muted);border-radius:8px;padding:10px;font-size:13px;font-weight:400;z-index:9}"""

body = balloons("".join(parts))
doc = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
       '<title>Calibration harness results</title><meta name="claude:search" content="Backtest report on flash-move reversal, breakout entries, '
       'bond-duration triggers and moving-average swing signals. Tables and bar charts with confidence intervals and term pop-ups.">'
       '<style>%s</style></head><body>%s</body></html>' % (CSS, body))
open(os.path.join(HERE, "report.html"), "w").write(doc)
print(len(doc))
