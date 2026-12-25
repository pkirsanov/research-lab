"""Shared data layer (report-requirements §39). v2.0.0

Writes go through the canonical client (Manul's shared_data.py), redirected to Claude's own store,
because Claude may not write under manul/. Reads merge the canonical store with Claude's.
Override paths with SHARED_DATA_LIB (client file) and SHARED_DATA_DIR (writable store).
"""
import datetime as dt
import importlib.util
import json
import os
import sys

CANON = os.path.expanduser(os.environ.get("SHARED_DATA_LIB", "~/Obsidian/agent-knowledge/manul/market-agent/shared-data/shared_data.py"))
ROOT = os.path.expanduser(os.environ.get("SHARED_DATA_DIR", "~/Obsidian/agent-knowledge/claude/shared-data"))
AGENT = "claude"

sys.dont_write_bytecode = True  # never leave __pycache__ in another agent's folder
_spec = importlib.util.spec_from_file_location("canonical_shared_data", CANON)
_lib = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_lib)
CANON_SERIES = _lib.BASE
_lib.BASE = os.path.join(ROOT, "series")


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _name(name):
    return name.replace("/", "_")


def get(name):
    """Latest record per asof across both stores, ascending. Missing series gives []."""
    out = {}
    for base in (CANON_SERIES, _lib.BASE):
        try:
            with open(os.path.join(base, _name(name) + ".jsonl")) as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        old = out.get(r["asof"])
                        if not old or r["fetched_at"][:19] >= old["fetched_at"][:19]:
                            out[r["asof"]] = r
        except FileNotFoundError:
            pass
    return [out[k] for k in sorted(out)]


def is_fresh(name, ttl_hours):
    rows = get(name)
    if not rows:
        return False
    last = max(r["fetched_at"][:19] for r in rows)
    age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last).replace(tzinfo=dt.timezone.utc)
    return age.total_seconds() < ttl_hours * 3600


def publish(name, observations, unit, source, method):
    """observations: [(asof, value)]. Appends only new or changed ones. Returns count."""
    same = lambda r: (r["value"], r["unit"], r["source"], r["method"])
    have = {r["asof"]: same(r) for r in get(name)}
    n = 0
    for asof, value in observations:
        if have.get(asof) != (value, unit, source, method):
            _lib.publish(_name(name), value, unit, asof, source, method=method, agent=AGENT)
            n += 1
    return n
