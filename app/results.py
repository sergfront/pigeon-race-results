"""Race results as a pure function of the event log.

No I/O here. The API loads events from the database into an EventLog and calls
compute_results(); tests build an EventLog in memory. All rules are documented in
docs/ASSUMPTIONS.md (numbers in comments refer to that file).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

TIMER_TYPES = {"arrival", "power_on", "clock_check"}
SUSPICIOUS_DRIFT = timedelta(seconds=60)


class EventError(ValueError):
    pass


def parse_ts(value: str) -> datetime:
    if not isinstance(value, str):
        raise EventError(f"timestamp must be a string, got {value!r}")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise EventError(f"bad timestamp {value!r}") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


REQUIRED = {
    "race": ["race_id", "release_at", "entries", "distances_m"],
    "arrival": ["timer_id", "seq", "race_id", "ring", "clock"],
    "power_on": ["timer_id", "seq", "clock"],
    "clock_check": ["timer_id", "seq", "clock", "true_time"],
    "ring_replaced": ["old_ring", "new_ring"],
}


def validate(ev: dict) -> None:
    if not isinstance(ev, dict):
        raise EventError("event must be a JSON object")
    t = ev.get("type")
    if t not in REQUIRED:
        raise EventError(f"unknown event type {t!r}")
    missing = [f for f in REQUIRED[t] if ev.get(f) in (None, "")]
    if missing:
        raise EventError(f"{t}: missing {', '.join(missing)}")
    for f in ("clock", "true_time", "release_at"):
        if f in REQUIRED[t]:
            parse_ts(ev[f])
    if t in TIMER_TYPES and not isinstance(ev["seq"], int):
        raise EventError("seq must be an integer")
    if t == "race":
        if not isinstance(ev["entries"], list) or not all(
                isinstance(x, dict) and x.get("ring") and x.get("loft_id") for x in ev["entries"]):
            raise EventError("race: entries must be a list of {ring, loft_id}")
        if not isinstance(ev["distances_m"], dict):
            raise EventError("race: distances_m must be an object loft_id -> meters")
        for x in ev["entries"]:
            if x["loft_id"] not in ev["distances_m"]:
                raise EventError(f"race: no distance for loft {x['loft_id']}")


def dedupe_key(ev: dict) -> str:
    t = ev["type"]
    if t in TIMER_TYPES:                       # 3
        return f"timer:{ev['timer_id']}:{ev['seq']}"
    if t == "race":                            # 4
        return f"race:{ev['race_id']}"
    return f"ring:{ev['old_ring']}:{ev['new_ring']}"  # 5


def canonical(ev: dict) -> str:
    return json.dumps(ev, sort_keys=True, separators=(",", ":"))


@dataclass
class EventLog:
    """In-memory view of all accepted events."""
    by_key: dict = field(default_factory=dict)

    def add(self, ev: dict) -> str:
        """Returns 'accepted', 'duplicate' or 'conflict'. Raises EventError on invalid input."""
        validate(ev)
        key = dedupe_key(ev)
        old = self.by_key.get(key)
        if old is None:
            self.by_key[key] = ev
            return "accepted"
        if ev["type"] == "race" and canonical(old) != canonical(ev):
            return "conflict"
        return "duplicate"

    def of_type(self, t: str):
        return [e for e in self.by_key.values() if e["type"] == t]


# ---------------------------------------------------------------- clocks

@dataclass
class Segment:
    index: int
    checks: list  # [(clock, offset)]


def _timer_segments(events: list[dict]) -> dict[int, Segment]:
    """seq -> Segment for every event of one timer (6, 7)."""
    out, seg = {}, Segment(0, [])
    segments = [seg]
    for e in sorted(events, key=lambda x: x["seq"]):
        if e["type"] == "power_on":
            seg = Segment(seg.index + 1, [])
            segments.append(seg)
        elif e["type"] == "clock_check":
            clock = parse_ts(e["clock"])
            seg.checks.append((clock, parse_ts(e["true_time"]) - clock))
        out[e["seq"]] = seg
    return out


def true_time(seg: Segment, clock: datetime):
    """Corrected time, or None if the clock in this segment cannot be trusted (7, 8, 9)."""
    if seg.index == 0:
        return clock
    if not seg.checks:
        return None
    _, offset = min(seg.checks, key=lambda c: abs(c[0] - clock))
    return clock + offset


def _timers(log: EventLog) -> dict[str, list]:
    timers: dict[str, list] = {}
    for e in log.by_key.values():
        if e["type"] in TIMER_TYPES:
            timers.setdefault(e["timer_id"], []).append(e)
    return timers


# ---------------------------------------------------------------- rings

def _ring_resolver(log: EventLog, entered: set[str]):
    new_to_old: dict[str, set] = {}
    for e in log.of_type("ring_replaced"):
        new_to_old.setdefault(e["new_ring"], set()).add(e["old_ring"])

    def resolve(ring: str):  # 17, 18
        seen, todo = set(), [ring]
        while todo:
            r = todo.pop()
            if r in entered:
                return r
            if r in seen:
                continue
            seen.add(r)
            todo.extend(new_to_old.get(r, ()))
        return None
    return resolve


# ---------------------------------------------------------------- results

def _round2(x: float) -> float:
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _analyse(log: EventLog, race_id: str):
    race = log.by_key.get(f"race:{race_id}")
    if race is None:
        return None
    release = parse_ts(race["release_at"])
    loft_of = {x["ring"]: x["loft_id"] for x in race["entries"]}
    resolve = _ring_resolver(log, set(loft_of))

    finish: dict[str, datetime] = {}
    pending, unknown, suspicious = [], [], []
    for timer_id, events in _timers(log).items():
        segs = _timer_segments(events)
        for e in events:
            if e["type"] == "clock_check" and segs[e["seq"]].index == 0:
                drift = parse_ts(e["true_time"]) - parse_ts(e["clock"])
                if abs(drift) > SUSPICIOUS_DRIFT:  # 10
                    suspicious.append({"timer_id": timer_id, "seq": e["seq"],
                                       "drift_seconds": drift.total_seconds()})
            if e["type"] != "arrival" or e["race_id"] != race_id:  # 11
                continue
            ring = resolve(e["ring"])
            if ring is None:  # 12, 18
                unknown.append({"loft_id": timer_id, "ring": e["ring"]})
                continue
            if loft_of[ring] != timer_id:  # 13 (timer_id == loft_id, 1)
                continue
            t = true_time(segs[e["seq"]], parse_ts(e["clock"]))
            if t is None:  # 9
                pending.append({"ring": ring, "loft_id": timer_id, "seq": e["seq"]})
                continue
            if t <= release:  # 14
                continue
            if ring not in finish or t < finish[ring]:  # 15
                finish[ring] = t

    pending = [p for p in pending if p["ring"] not in finish]
    rows = []
    for ring, t in finish.items():
        minutes = (t - release).total_seconds() / 60
        dist = float(race["distances_m"][loft_of[ring]])
        rows.append({"ring": ring, "speed_m_per_min": _round2(dist / minutes)})  # 16
    rows.sort(key=lambda r: (-r["speed_m_per_min"], r["ring"]))
    return {
        "results": rows,
        "pending_clock": pending,
        "unknown_rings": unknown,
        "suspicious_timers": suspicious,
        "not_arrived": sorted(set(loft_of) - set(finish) - {p["ring"] for p in pending}),
    }


def compute_results(log: EventLog, race_id: str):
    a = _analyse(log, race_id)
    return None if a is None else a["results"]


def diagnostics(log: EventLog, race_id: str):
    a = _analyse(log, race_id)
    if a is None:
        return None
    return {k: v for k, v in a.items() if k != "results"}
