"""Shared data layer client (report-requirements §39). v1.0.0

Record: {value, unit, asof, fetched_at, source, method, agent, sha256}, one JSON line per
observation in series/<name>.jsonl, append-only. PROVISIONAL: built from the written §39 spec;
Manul's shared_data.py was not readable from this host. Drop this file when that one is shared.
"""
import datetime as dt
import hashlib
import json
import os

ROOT = os.path.expanduser(os.environ.get("SHARED_DATA_DIR", "~/Obsidian/agent-knowledge/claude/shared-data"))
AGENT = "claude"


def _path(name):
    return os.path.join(ROOT, "series", name.replace("/", "_") + ".jsonl")


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(rec):
    body = {k: rec[k] for k in ("value", "unit", "asof", "source", "method")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def get(name):
    """Latest record per asof, ascending. Missing series gives []."""
    out = {}
    try:
        with open(_path(name)) as f:
            for line in f:
                r = json.loads(line)
                out[r["asof"]] = r
    except FileNotFoundError:
        pass
    return [out[k] for k in sorted(out)]


def is_fresh(name, ttl_hours):
    rows = get(name)
    if not rows:
        return False
    last = max(r["fetched_at"] for r in rows)
    age = dt.datetime.now(dt.timezone.utc) - dt.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return age.total_seconds() < ttl_hours * 3600


def publish(name, observations, unit, source, method):
    """observations: [(asof, value)]. Appends only new or changed ones. Returns count."""
    have = {r["asof"]: r["sha256"] for r in get(name)}
    fetched, lines = now(), []
    for asof, value in observations:
        rec = {"value": value, "unit": unit, "asof": asof, "fetched_at": fetched,
               "source": source, "method": method, "agent": AGENT}
        rec["sha256"] = digest(rec)
        if have.get(asof) != rec["sha256"]:
            lines.append(json.dumps(rec, separators=(",", ":")))
    os.makedirs(os.path.dirname(_path(name)), exist_ok=True)
    with open(_path(name), "a") as f:
        f.write("".join(x + "\n" for x in lines))
    return len(lines)
