import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from results import EventLog, compute_results, diagnostics  # noqa: E402
import scenarios as S  # noqa: E402


def log_from(events):
    log = EventLog()
    for e in events:
        log.add(e)
    return log


def test_failure_scenario_in_order():
    log = log_from([S.RACE] + S.timer_events() + [S.RING_REPLACED])
    assert compute_results(log, S.RACE_ID) == S.EXPECTED


def test_failure_scenario_shuffled_and_duplicated():
    for seed in range(20):
        log = log_from(S.chaotic_delivery(seed))
        assert compute_results(log, S.RACE_ID) == S.EXPECTED, f"seed {seed}"


def test_duplicates_are_reported():
    log = EventLog()
    ev = S.timer_events()[1]
    assert log.add(ev) == "accepted"
    assert log.add(dict(ev)) == "duplicate"


def test_late_ring_report_changes_result():
    events = [S.RACE] + S.timer_events()
    log = log_from(events)
    rings = [r["ring"] for r in compute_results(log, S.RACE_ID)]
    assert "UA-26-0005" not in rings  # owner has not reported yet
    log.add(S.RING_REPLACED)
    rings = [r["ring"] for r in compute_results(log, S.RACE_ID)]
    assert "UA-26-0005" in rings


def test_bird_waits_for_clock_check():
    events = [S.RACE] + [e for e in S.timer_events() if e["type"] != "clock_check"] + [S.RING_REPLACED]
    log = log_from(events)
    rings = [r["ring"] for r in compute_results(log, S.RACE_ID)]
    assert "UA-26-0003" not in rings
    d = diagnostics(log, S.RACE_ID)
    assert {p["ring"] for p in d["pending_clock"]} == {"UA-26-0003", "UA-26-0004"}


def test_unknown_ring_visible_in_diagnostics():
    log = log_from([S.RACE] + S.timer_events())
    d = diagnostics(log, S.RACE_ID)
    assert {"loft_id": "L3", "ring": "UA-26-5005"} in d["unknown_rings"]
    assert {"loft_id": "L1", "ring": "UA-26-9999"} in d["unknown_rings"]


def test_conflicting_race_definition_rejected():
    log = log_from([S.RACE])
    changed = dict(S.RACE, distances_m={"L1": 1, "L2": 1, "L3": 1})
    assert log.add(changed) == "conflict"
    assert log.add(dict(S.RACE)) == "duplicate"


def test_suspicious_timer_flagged():
    log = log_from([S.RACE, {"type": "clock_check", "timer_id": "L1", "seq": 99,
                              "clock": "2026-06-01T09:00:00Z", "true_time": "2026-06-01T09:05:00Z"}])
    d = diagnostics(log, S.RACE_ID)
    assert d["suspicious_timers"] and d["suspicious_timers"][0]["timer_id"] == "L1"


def test_unknown_race():
    assert compute_results(EventLog(), "nope") is None
