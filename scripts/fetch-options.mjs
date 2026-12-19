#!/usr/bin/env node
/*
 * fetch-options.mjs — build same-origin option-chain snapshots for the
 * Options Structure Lab.
 *
 * Runs SERVER-SIDE in CI (GitHub Actions), where the browser CORS restriction
 * does not apply, so it can read a public delayed-quote feed directly and
 * attach the canonical rows from data/bars/. It trims each chain and writes compact
 * JSON into data/options/<TICKER>.json. The Pages deploy then serves those files
 * from the site's OWN origin (<site-root>/data/options/...),
 * so the browser reads them with no CORS and no external proxy — immune to any
 * DNS filtering of public proxy services.
 *
 * Upstream order is CBOE first, Yahoo second. CBOE's delayed-quotes feed is the
 * richer source (per-contract IV, OI, bid/ask/last in one response) but it sits
 * behind Cloudflare and answers 403 to non-browser clients from every network
 * this project has measured — the runner included. Yahoo's v7 options endpoint is
 * the source the universe file and the page's own browser fallback already name,
 * and it answers from the runner network, so it is the fallback that actually
 * carries a rebuild. Yahoo requires a crumb+cookie pair on v7 (the v8 chart
 * endpoint used by fetch-bars.mjs needs neither, which is why bars never hit this).
 *
 * Best-effort by design: a failing ticker is skipped and the process still
 * exits 0 so a data hiccup never blocks the site deploy.
 */
import { readFileSync, mkdirSync, writeFileSync } from 'node:fs';

const OUT_DIR = 'data/options';
const BARS_DIR = 'data/bars';
const UNIVERSE = 'options-structure-universe.json';
const MAX_EXP = 10;        // keep the nearest N future expiries (tool caps nExp at 10)
const STRIKE_PCT = 0.35;   // keep strikes within +/- this fraction of spot
const FETCH_CONCURRENCY = positiveInteger(process.env.OPTION_FETCH_CONCURRENCY, 4);
const CACHE_WINDOW = process.env.BRIEF_WINDOW || null;
const CACHE_DATE = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit'
}).format(new Date());
// Currently-deployed snapshots (last-good fallback). Derived from the CI environment so no
// account or repository name is hardcoded here; override with OPTIONS_LIVE_BASE when running
// outside GitHub Actions.
const LIVE_BASE = process.env.OPTIONS_LIVE_BASE || (() => {
  const slug = process.env.GITHUB_REPOSITORY || '';
  const [owner, repo] = slug.split('/');
  return owner && repo ? `https://${owner}.github.io/${repo}/data/options/` : '';
})();

// CBOE index symbols take a leading underscore (_SPX, _VIX, ...).
const CBOE_INDEX = new Set(['SPX', 'VIX', 'NDX', 'RUT', 'XSP', 'DJX', 'OEX', 'MRUT', 'VIXW']);

function isIndex(id, alt) {
  return CBOE_INDEX.has(id) || !!(alt && alt.yahoo && alt.yahoo.startsWith('^'));
}
function cboeSymbol(id, alt) { return (isIndex(id, alt) ? '_' : '') + id; }
function yahooSymbol(id, alt) { return (alt && alt.yahoo) ? alt.yahoo : id; }
function positiveInteger(value, fallback) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback;
}
function readJSON(path, fallback) { try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return fallback; } }

// Bars have one owner: fetch-bars.mjs. Every tool, including options, consumes
// the same canonical ticker history rather than issuing another Yahoo request.
function canonicalBars(id, alt) {
  const snapshot = readJSON(BARS_DIR + '/' + yahooSymbol(id, alt) + '.json', null);
  return (snapshot && Array.isArray(snapshot.rows) && snapshot.rows.length) ? snapshot.rows : null;
}

async function getJSON(url) {
  // CBOE's CDN answers 403 to a request that carries no Referer, whatever the User-Agent says.
  // That is a referer check, not an IP block: the same URL answers 200 once the header is present,
  // from a laptop and from the runner alike. Sending the bare origin is enough.
  const r = await fetch(url, { headers: {
    'User-Agent': 'Mozilla/5.0 (research-lab options snapshot)',
    'Accept': 'application/json',
    'Referer': 'https://www.cboe.com/'
  } });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}

/* ── Yahoo v7 options: crumb + cookie bootstrap ──────────────────────────────────────────────────
   v7/finance/options answers 401 "Invalid Crumb" without a crumb, and the crumb endpoint answers
   "Invalid Cookie" without a session cookie. The chart endpoint sets no cookie, so the cookie has
   to come from a host that does. Both halves are cached for the life of the process: one crumb
   serves every ticker, and re-bootstrapping per ticker is what draws Yahoo's rate limiter. */
const YAHOO_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
const YAHOO_HOSTS = ['query2.finance.yahoo.com', 'query1.finance.yahoo.com'];
let yahooAuth = null;          // { crumb, cookie } once resolved
let yahooAuthFailed = false;   // a failed bootstrap is not retried per ticker

function setCookies(headers, jar) {
  const raw = typeof headers.getSetCookie === 'function' ? headers.getSetCookie() : [];
  for (const line of (raw.length ? raw : [headers.get('set-cookie')]).filter(Boolean)) {
    const pair = String(line).split(';')[0];
    if (pair && pair.includes('=')) jar.set(pair.split('=')[0].trim(), pair.split('=').slice(1).join('='));
  }
}

async function bootstrapYahooAuth() {
  for (const host of YAHOO_HOSTS) {
    const jar = new Map();
    try {
      // Warm the session on the chart endpoint first: it is the same host family and needs no crumb.
      const warm = await fetch(`https://${host}/v8/finance/chart/SPY?interval=1d&range=1d`,
        { headers: { 'User-Agent': YAHOO_UA } });
      setCookies(warm.headers, jar);
      const crumbRes = await fetch(`https://${host}/v1/test/getcrumb`,
        { headers: { 'User-Agent': YAHOO_UA, ...(jar.size ? { Cookie: [...jar].map(([k, v]) => `${k}=${v}`).join('; ') } : {}) } });
      const crumb = (await crumbRes.text()).trim();
      // A crumb is a short opaque token; an error body or an empty string is not one.
      if (crumbRes.ok && crumb && crumb.length < 64 && !crumb.startsWith('{')) {
        return { crumb, cookie: [...jar].map(([k, v]) => `${k}=${v}`).join('; ') };
      }
    } catch { /* try the next host */ }
  }
  return null;
}

async function yahooAuthPair() {
  if (yahooAuth) return yahooAuth;
  if (yahooAuthFailed) return null;
  yahooAuth = await bootstrapYahooAuth();
  if (!yahooAuth) yahooAuthFailed = true;
  return yahooAuth;
}

async function getYahooOptions(sym) {
  const auth = await yahooAuthPair();
  if (!auth) throw new Error('yahoo crumb unavailable');
  const headers = { 'User-Agent': YAHOO_UA };
  if (auth.cookie) headers.Cookie = auth.cookie;
  const url = `https://query2.finance.yahoo.com/v7/finance/options/${encodeURIComponent(sym)}?crumb=${encodeURIComponent(auth.crumb)}`;
  const r = await fetch(url, { headers });
  if (!r.ok) throw new Error('yahoo HTTP ' + r.status);
  return r.json();
}

// Yahoo v7 → the same compact {spot, asof, exps, o:[{e,t,k,iv,oi,v,b,a,l}]} the CBOE path emits,
// so every downstream reader (parsePagesChain, the owner state, the anomaly model) sees one shape.
// Expiry arrives as a unix second; the CBOE path stores epoch seconds too.
function trimYahoo(j) {
  const res = j && j.optionChain && Array.isArray(j.optionChain.result) ? j.optionChain.result[0] : null;
  if (!res) return null;
  const spot = res.quote && isFinite(res.quote.regularMarketPrice) ? res.quote.regularMarketPrice : null;
  const now = Date.now() / 1000;
  const rows = [];
  const expSet = new Set();
  for (const opt of (Array.isArray(res.options) ? res.options : [])) {
    const ep = Math.floor(opt.expirationDate);
    if (!isFinite(ep) || ep < now - 86400) continue;                        // drop expired
    for (const [side, t] of [['calls', 'C'], ['puts', 'P']]) {
      for (const r of (Array.isArray(opt[side]) ? opt[side] : [])) {
        const k = +r.strike;
        if (!isFinite(k)) continue;
        if (spot > 0 && Math.abs(k - spot) > spot * STRIKE_PCT) continue;    // trim wings
        rows.push({ ep, t, k, r });
        expSet.add(ep);
      }
    }
  }
  const exps = [...expSet].sort((a, b) => a - b).slice(0, MAX_EXP);
  const keep = new Set(exps);
  const o = rows.filter(x => keep.has(x.ep)).map(x => ({
    e: x.ep, t: x.t, k: x.k,
    iv: +x.r.impliedVolatility || 0, oi: +x.r.openInterest || 0, v: +x.r.volume || 0,
    b: +x.r.bid || 0, a: +x.r.ask || 0, l: +x.r.lastPrice || 0
  }));
  if (!o.length) return null;
  const asof = res.quote && isFinite(res.quote.regularMarketTime)
    ? new Date(res.quote.regularMarketTime * 1000).toISOString() : null;
  return { spot, asof, exps, o };
}

// currently-deployed snapshot for a ticker, used as a last-good fallback so a
// transient upstream failure never wipes the live site's option data.
async function lastGood(id) {
  if (!LIVE_BASE) return null;
  try {
    const r = await fetch(LIVE_BASE + encodeURIComponent(id) + '.json', { headers: { 'User-Agent': 'research-lab last-good snapshot' } });
    if (!r.ok) return null;
    const j = await r.json();
    return (j && Array.isArray(j.o) && j.o.length) ? j : null;
  } catch { return null; }
}

// Carry the currently-deployed snapshot forward when a fresh fetch fails, so the
// live site never loses a ticker's option data to a transient upstream hiccup.
// Writes the last-good record (its own spot/asof/o/bars) + an index row and
// returns true; returns false only when no last-good snapshot exists.
async function carryForward(id) {
  const rec = await lastGood(id);
  if (!rec) return null;
  writeFileSync(OUT_DIR + '/' + id + '.json', JSON.stringify(rec));
  const exps = new Set(rec.o.map(x => x.e)).size;                          // distinct expiries → fresh-path index shape
  console.log('kept ' + id + ' (last-good, no fresh chain)  contracts=' + rec.o.length);
  return { sym: id, spot: rec.spot, asof: rec.asof, exps, n: rec.o.length, bars: Array.isArray(rec.bars) ? rec.bars.length : 0, carried: true };
}

// CBOE delayed_quotes → compact {spot, asof, exps, o:[{e,t,k,iv,oi,v,b,a,l}]}
function trimCBOE(j) {
  const d = j && j.data;
  if (!d || !Array.isArray(d.options) || !d.options.length) return null;
  const spot = (d.current_price != null ? d.current_price : d.close);
  const now = Date.now() / 1000;
  const rows = [];
  const expSet = new Set();
  for (const r of d.options) {
    const m = (r.option || '').match(/(\d{2})(\d{2})(\d{2})([CP])(\d{8})$/); // OCC tail: YYMMDD C/P strike*1000
    if (!m) continue;
    const ep = Math.floor(Date.parse('20' + m[1] + '-' + m[2] + '-' + m[3] + 'T20:00:00Z') / 1000);
    if (!isFinite(ep) || ep < now - 86400) continue;                        // drop expired
    const k = (+m[5]) / 1000;
    if (!isFinite(k) || (spot > 0 && Math.abs(k - spot) > spot * STRIKE_PCT)) continue; // trim wings
    rows.push({ ep, t: m[4], k, r });
    expSet.add(ep);
  }
  const exps = [...expSet].sort((a, b) => a - b).slice(0, MAX_EXP);
  const keep = new Set(exps);
  const o = rows.filter(x => keep.has(x.ep)).map(x => ({
    e: x.ep, t: x.t, k: x.k,
    iv: +x.r.iv || 0, oi: +x.r.open_interest || 0, v: +x.r.volume || 0,
    b: +x.r.bid || 0, a: +x.r.ask || 0, l: +x.r.last_trade_price || 0
  }));
  return { spot: (isFinite(spot) ? spot : null), asof: d.last_trade_time || null, exps, o };
}

async function mapConcurrent(items, limit, worker) {
  const results = new Array(items.length);
  let nextIndex = 0;
  async function runWorker() {
    while (nextIndex < items.length) {
      const index = nextIndex++;
      results[index] = await worker(items[index]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, runWorker));
  return results;
}

async function refreshEntry(entry) {
  const id = entry.id;
  const existingPath = OUT_DIR + '/' + id + '.json';
  const existing = readJSON(existingPath, null);
  if (CACHE_WINDOW && existing && existing.refreshDate === CACHE_DATE && existing.refreshWindow === CACHE_WINDOW && Array.isArray(existing.o) && existing.o.length) {
    const exps = new Set(existing.o.map((contract) => contract.e)).size;
    console.log('reuse ' + id + '  contracts=' + existing.o.length + ' (git cache ' + CACHE_DATE + '/' + CACHE_WINDOW + ')');
    return { sym: id, spot: existing.spot, asof: existing.asof, exps, n: existing.o.length, bars: Array.isArray(existing.bars) ? existing.bars.length : 0, cached: true };
  }
  try {
    // CBOE first: richer per-contract fields. Yahoo second: the source the universe file and the
    // page's own browser fallback name, and the one that answers from the runner network.
    let chain = null;
    let via = 'cboe';
    try {
      chain = trimCBOE(await getJSON('https://cdn.cboe.com/api/global/delayed_quotes/options/' + cboeSymbol(id, entry.alt) + '.json'));
    } catch (err) {
      console.log('cboe ' + id + ' failed (' + ((err && err.message) || err) + '); trying yahoo');
    }
    if (!chain || !chain.o.length) {
      try {
        chain = trimYahoo(await getYahooOptions(yahooSymbol(id, entry.alt)));
        via = 'yahoo';
      } catch (err) {
        console.log('yahoo ' + id + ' failed (' + ((err && err.message) || err) + ')');
      }
    }
    if (!chain || !chain.o.length) {
      const carried = await carryForward(id);
      if (!carried) console.log('skip ' + id + ' (no chain, no last-good)');
      return carried;
    }

    const bars = canonicalBars(id, entry.alt);
    const rec = { sym: id, spot: chain.spot, asof: chain.asof, fetched: new Date().toISOString(), refreshDate: CACHE_DATE, refreshWindow: CACHE_WINDOW, source: via, o: chain.o };
    if (bars) rec.bars = bars;
    writeFileSync(OUT_DIR + '/' + id + '.json', JSON.stringify(rec));
    console.log('ok   ' + id + '  via=' + via + '  spot=' + chain.spot + '  exps=' + chain.exps.length + '  contracts=' + chain.o.length + (bars ? ('  bars=' + bars.length + ' (canonical)') : '  (no canonical bars)'));
    return { sym: id, spot: chain.spot, asof: chain.asof, exps: chain.exps.length, n: chain.o.length, bars: bars ? bars.length : 0 };
  } catch (err) {
    const carried = await carryForward(id);
    if (!carried) console.log('FAIL ' + id + ': ' + ((err && err.message) || err));
    return carried;
  }
}

async function main() {
  const uni = JSON.parse(readFileSync(UNIVERSE, 'utf8'));
  const entries = (uni.entries || []).filter(e => e && e.id);
  mkdirSync(OUT_DIR, { recursive: true });

  console.log('refreshing ' + entries.length + ' option chains with concurrency=' + FETCH_CONCURRENCY + '; canonical bars are reused');
  const index = (await mapConcurrent(entries, FETCH_CONCURRENCY, refreshEntry)).filter(Boolean);
  const returned = new Set(index.map((row) => row.sym));
  const missing = entries.map((entry) => entry.id).filter((id) => !returned.has(id));
  const carriedCount = index.filter((row) => row.carried).length;
  writeFileSync(OUT_DIR + '/index.json', JSON.stringify({
    updated: new Date().toISOString(), refreshDate: CACHE_DATE, refreshWindow: CACHE_WINDOW,
    expected: entries.length, count: index.length, freshCount: index.length - carriedCount,
    carriedCount, missing, tickers: index
  }));
  console.log('\nwrote ' + index.length + '/' + entries.length + ' tickers to ' + OUT_DIR);
}

main().catch(e => { console.error('fatal:', e); process.exit(0); }); // never fail the site deploy
