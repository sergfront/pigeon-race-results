"""Hand-written failure scenario with known correct results.

Used by the unit tests (pure logic) and by scripts/replay.py (full stack over HTTP).
Release 07:00:00 UTC. Expected speeds are computed by hand in the comments.
"""
import random

RACE_ID = "R-2026-06-01"

RACE = {
    "type": "race",
    "race_id": RACE_ID,
    "release_at": "2026-06-01T07:00:00Z",
    "entries": [
        {"ring": "UA-26-0001", "loft_id": "L1"},  # normal bird
        {"ring": "UA-26-0002", "loft_id": "L1"},  # entered before release + repeats
        {"ring": "UA-26-0003", "loft_id": "L2"},  # loft L2 has a power outage
        {"ring": "UA-26-0004", "loft_id": "L2"},  # arrives in a segment without clock_check -> pending
        {"ring": "UA-26-0005", "loft_id": "L3"},  # ring replaced, reported late
        {"ring": "UA-26-0006", "loft_id": "L3"},  # visits L1 first, then home
        {"ring": "UA-26-0007", "loft_id": "L3"},  # lost, never arrives
    ],
    "distances_m": {"L1": 120000, "L2": 150000, "L3": 90000},
}


def timer_events():
    ev = []
    # ---- L1: accurate clock all race
    ev += [
        {"type": "arrival", "timer_id": "L1", "seq": 1, "race_id": RACE_ID, "ring": "UA-26-0002",
         "clock": "2026-06-01T06:58:00Z"},  # before release -> ignored
        # 0001: 120000 m / 100 min = 1200.00
        {"type": "arrival", "timer_id": "L1", "seq": 2, "race_id": RACE_ID, "ring": "UA-26-0001",
         "clock": "2026-06-01T08:40:00Z"},
        # 0006 rests in the wrong loft -> ignored for L1
        {"type": "arrival", "timer_id": "L1", "seq": 3, "race_id": RACE_ID, "ring": "UA-26-0006",
         "clock": "2026-06-01T08:41:00Z"},
        # 0002: 120000 / 110 min = 1090.909... -> 1090.91
        {"type": "arrival", "timer_id": "L1", "seq": 4, "race_id": RACE_ID, "ring": "UA-26-0002",
         "clock": "2026-06-01T08:50:00Z"},
        # repeat entry of 0002 -> ignored
        {"type": "arrival", "timer_id": "L1", "seq": 5, "race_id": RACE_ID, "ring": "UA-26-0002",
         "clock": "2026-06-01T08:55:00Z"},
        # not entered in the race -> ignored
        {"type": "arrival", "timer_id": "L1", "seq": 6, "race_id": RACE_ID, "ring": "UA-26-9999",
         "clock": "2026-06-01T08:56:00Z"},
    ]
    # ---- L2: outage at ~07:30, clock resets to 2000-01-01T00:00:00
    ev += [
        {"type": "power_on", "timer_id": "L2", "seq": 1, "clock": "2000-01-01T00:00:00Z"},
        # true time = 2000-01-01T00:10:00 + offset; offset from clock_check below = 2026-06-01T07:30:00 - 2000-01-01
        # -> true 07:40:00 ... arrival clock 02:00:00 -> true 09:30:00
        # 0003: 150000 m / 150 min = 1000.00
        {"type": "arrival", "timer_id": "L2", "seq": 2, "race_id": RACE_ID, "ring": "UA-26-0003",
         "clock": "2000-01-01T02:00:00Z"},
        {"type": "clock_check", "timer_id": "L2", "seq": 3, "clock": "2000-01-01T03:00:00Z",
         "true_time": "2026-06-01T10:30:00Z"},
        # second outage: new segment, no clock_check ever -> 0004 pending
        {"type": "power_on", "timer_id": "L2", "seq": 4, "clock": "2000-01-01T00:00:00Z"},
        {"type": "arrival", "timer_id": "L2", "seq": 5, "race_id": RACE_ID, "ring": "UA-26-0004",
         "clock": "2000-01-01T00:20:00Z"},
    ]
    # ---- L3: accurate clock; 0005 wears new ring UA-26-5005
    ev += [
        # 0005 (as UA-26-5005): 90000 m / 75 min = 1200.00 -> tie with 0001, ordered by ring
        {"type": "arrival", "timer_id": "L3", "seq": 1, "race_id": RACE_ID, "ring": "UA-26-5005",
         "clock": "2026-06-01T08:15:00Z"},
        # 0006 home: 90000 / 120 min = 750.00
        {"type": "arrival", "timer_id": "L3", "seq": 2, "race_id": RACE_ID, "ring": "UA-26-0006",
         "clock": "2026-06-01T09:00:00Z"},
        # arrival for another race -> ignored
        {"type": "arrival", "timer_id": "L3", "seq": 3, "race_id": "R-OTHER", "ring": "UA-26-0007",
         "clock": "2026-06-01T09:05:00Z"},
    ]
    return ev


RING_REPLACED = {"type": "ring_replaced", "old_ring": "UA-26-0005", "new_ring": "UA-26-5005"}

EXPECTED = [
    {"ring": "UA-26-0001", "speed_m_per_min": 1200.00},
    {"ring": "UA-26-0005", "speed_m_per_min": 1200.00},
    {"ring": "UA-26-0002", "speed_m_per_min": 1090.91},
    {"ring": "UA-26-0003", "speed_m_per_min": 1000.00},
    {"ring": "UA-26-0006", "speed_m_per_min": 750.00},
]


def chaotic_delivery(seed=7):
    """All events in a hostile order: shuffled, every event sent twice, ring report last."""
    rnd = random.Random(seed)
    evs = [RACE] + timer_events()
    evs = evs + [dict(e) for e in evs]  # retries
    rnd.shuffle(evs)
    return evs + [RING_REPLACED]
