#!/usr/bin/env python3
"""Replays the hand-written failure scenario over HTTP and checks the results.

Usage: python3 scripts/replay.py [http://localhost:8000]
Stdlib only, so it runs on a clean machine without pip.
Uses a fresh race_id each run so it does not collide with earlier runs.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import scenarios as S  # noqa: E402

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
SUFFIX = f"-{int(time.time())}"


def rename(ev):
    """Fresh race, lofts and timers per run, so repeated runs and the simulator never interfere."""
    ev = dict(ev)
    if ev.get("race_id"):
        ev["race_id"] += SUFFIX
    if ev.get("timer_id"):
        ev["timer_id"] += SUFFIX
    if ev["type"] == "race":
        ev["entries"] = [dict(x, loft_id=x["loft_id"] + SUFFIX) for x in ev["entries"]]
        ev["distances_m"] = {k + SUFFIX: v for k, v in ev["distances_m"].items()}
    return ev


def post(ev):
    req = urllib.request.Request(BASE + "/events", data=json.dumps(ev).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())


def main():
    race_id = S.RACE_ID + SUFFIX
    codes = [post(rename(e)) for e in S.chaotic_delivery(seed=int(time.time()) % 1000)]
    bad = [c for c in codes if not 200 <= c < 300]
    got = get(f"/races/{race_id}/results")
    ok = got == S.EXPECTED and not bad
    print(json.dumps({"race_id": race_id, "posted": len(codes), "non_2xx": bad,
                      "expected": S.EXPECTED, "got": got,
                      "diagnostics": get(f"/races/{race_id}/diagnostics")}, indent=2, ensure_ascii=False))
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
