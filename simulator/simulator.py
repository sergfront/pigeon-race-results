#!/usr/bin/env python3
"""Timer simulator.

Plays a club race over and over while the app runs. It knows the true flight times,
so after each race it asks the app for results and logs MATCH or MISMATCH.

Hostile on purpose (everything the brief warns about):
  - retries: ~25% of events are sent twice
  - order: events are shuffled; one timer goes silent and flushes everything at the end
  - power outage on one timer: clock resets to 2000-01-01, judge's clock_check comes later
  - one bird wears a replacement ring; the owner reports it after the race (or never)
  - entries before release, repeat entries, birds not in the race
Stdlib only.
"""
import json
import os
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

APP = os.environ.get("APP_URL", "http://app:8000").rstrip("/")
PAUSE = float(os.environ.get("RACE_PAUSE_SECONDS", "60"))
SEND_SECONDS = float(os.environ.get("SEND_SECONDS", "30"))
LOFTS = int(os.environ.get("LOFTS", "5"))
BIRDS_PER_LOFT = int(os.environ.get("BIRDS_PER_LOFT", "4"))
RESET = datetime(2000, 1, 1, tzinfo=timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg, **kw):
    print(json.dumps({"t": iso(datetime.now(timezone.utc)), "msg": msg, **kw}, ensure_ascii=False), flush=True)


def post(ev, tries=5):
    data = json.dumps(ev).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(APP + "/events", data=data, method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return e.code
        except OSError:
            pass
        time.sleep(1 + i)  # a real timer retries; the app must tolerate the resulting duplicates
    return None


def get(path):
    with urllib.request.urlopen(APP + path, timeout=10) as r:
        return json.loads(r.read())


def wait_for_app():
    while True:
        try:
            get("/health")
            return
        except Exception:
            time.sleep(2)


class Timer:
    def __init__(self, timer_id):
        self.id, self.seq, self.events = timer_id, 0, []

    def emit(self, type_, **fields):
        self.seq += 1
        self.events.append({"type": type_, "timer_id": self.id, "seq": self.seq, **fields})


def build_race(n, rnd):
    race_id = f"SIM-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{n}"
    release = datetime.now(timezone.utc).replace(microsecond=0)
    lofts = [f"{race_id}-L{i + 1}" for i in range(LOFTS)]
    distances = {l: rnd.randint(60_000, 300_000) for l in lofts}
    entries, truth = [], {}
    for l in lofts:
        for b in range(BIRDS_PER_LOFT):
            ring = f"UA-26-{n:03d}{lofts.index(l)}{b}"
            entries.append({"ring": ring, "loft_id": l})
    timers = {l: Timer(l) for l in lofts}

    outage_loft = rnd.choice(lofts)
    outage_at = release + timedelta(minutes=rnd.randint(20, 60))
    swapped = rnd.choice([e for e in entries if e["loft_id"] != outage_loft])
    new_ring = swapped["ring"] + "-N"
    report_ring = rnd.random() < 0.7  # owners sometimes never report

    arrivals = []
    for e in entries:
        if rnd.random() < 0.1:
            continue  # lost bird
        speed = rnd.uniform(700, 1600)  # m/min
        t = release + timedelta(minutes=distances[e["loft_id"]] / speed)
        t = t.replace(microsecond=0) + timedelta(seconds=1)
        ring = new_ring if e is swapped else e["ring"]
        arrivals.append((t, e["loft_id"], ring, e["ring"]))
        if ring != new_ring or report_ring:
            truth[e["ring"]] = float(Decimal(repr(distances[e["loft_id"]] / ((t - release).total_seconds() / 60)))
                                       .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if rnd.random() < 0.3:  # repeat entry
            arrivals.append((t + timedelta(minutes=rnd.randint(1, 30)), e["loft_id"], ring, None))
    for l in lofts:  # entries before release, birds not in the race
        arrivals.append((release - timedelta(minutes=5), l, entries[lofts.index(l) * BIRDS_PER_LOFT]["ring"], None))
        arrivals.append((release + timedelta(minutes=rnd.randint(30, 200)), l, f"UA-26-STRAY{rnd.randint(1, 99)}", None))
    arrivals.sort()

    outage_done = False
    for t, l, ring, _ in arrivals:
        tm = timers[l]
        if l == outage_loft and not outage_done and t >= outage_at:
            tm.emit("power_on", clock=iso(RESET))
            outage_done = True
        if l == outage_loft and outage_done:
            clock = RESET + (t - outage_at)
        else:
            clock = t
        tm.emit("arrival", race_id=race_id, ring=ring, clock=iso(clock))
    if not outage_done:
        timers[outage_loft].emit("power_on", clock=iso(RESET))
        outage_done = True
    check_true = outage_at + timedelta(hours=6)
    timers[outage_loft].emit("clock_check", clock=iso(RESET + (check_true - outage_at)), true_time=iso(check_true))

    race = {"type": "race", "race_id": race_id, "release_at": iso(release),
            "entries": entries, "distances_m": distances}
    late = [{"type": "ring_replaced", "old_ring": swapped["ring"], "new_ring": new_ring}] if report_ring else []
    expected = sorted(({"ring": r, "speed_m_per_min": s} for r, s in truth.items()),
                      key=lambda x: (-x["speed_m_per_min"], x["ring"]))
    return race, timers, late, expected, {"outage_loft": outage_loft, "ring_swapped": swapped["ring"],
                                          "ring_reported": report_ring}


def run_race(n, rnd):
    race, timers, late, expected, notes = build_race(n, rnd)
    post(race)
    silent = rnd.choice(list(timers))  # this timer goes quiet and flushes at the end
    live = [e for l, t in timers.items() if l != silent for e in t.events]
    rnd.shuffle(live)
    queue = live + timers[silent].events + late
    queue += [dict(e) for e in rnd.sample(queue, k=len(queue) // 4)]  # retries
    log("race started", race_id=race["race_id"], events=len(queue), silent_timer=silent, **notes)
    delay = SEND_SECONDS / max(1, len(queue))
    for ev in queue:
        post(ev)
        time.sleep(delay)
    got = get(f"/races/{race['race_id']}/results")
    status = "MATCH" if got == expected else "MISMATCH"
    log(status, race_id=race["race_id"], results=len(got), expected=len(expected),
        **({} if status == "MATCH" else {"got": got, "expected": expected}))


def main():
    rnd = random.Random(int(os.environ.get("SEED", time.time())))
    wait_for_app()
    log("simulator up", app=APP)
    n = 0
    while True:
        n += 1
        try:
            run_race(n, rnd)
        except Exception as e:  # keep the season going
            log("race failed", error=repr(e))
        time.sleep(PAUSE)


if __name__ == "__main__":
    main()
