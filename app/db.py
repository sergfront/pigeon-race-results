"""PostgreSQL storage: one append-only table of raw events, deduplicated by key."""
import json
import os
import time

import psycopg

from results import EventLog, canonical, dedupe_key, validate

DSN = os.environ.get("DATABASE_URL", "postgresql://pigeons:pigeons@localhost:5432/pigeons")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    dedupe_key  TEXT UNIQUE NOT NULL,
    type        TEXT NOT NULL,
    race_id     TEXT,
    payload     JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_type ON events (type);
"""


def connect(retries: int = 30):
    last = None
    for _ in range(retries):
        try:
            return psycopg.connect(DSN, autocommit=True)
        except psycopg.OperationalError as e:  # db still starting
            last = e
            time.sleep(1)
    raise last


def init():
    with connect() as c:
        c.execute(SCHEMA)


def store(ev: dict) -> str:
    """'accepted' | 'duplicate' | 'conflict'. Idempotent under concurrent retries."""
    validate(ev)
    key = dedupe_key(ev)
    with connect() as c:
        row = c.execute(
            "INSERT INTO events (dedupe_key, type, race_id, payload) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (dedupe_key) DO NOTHING RETURNING id",
            (key, ev["type"], ev.get("race_id"), json.dumps(ev)),
        ).fetchone()
        if row:
            return "accepted"
        if ev["type"] == "race":
            old = c.execute("SELECT payload FROM events WHERE dedupe_key = %s", (key,)).fetchone()[0]
            if canonical(old) != canonical(ev):
                return "conflict"
        return "duplicate"


def load_log() -> EventLog:
    """Whole log. A club season is small; see docs/ASSUMPTIONS.md (2)."""
    log = EventLog()
    with connect() as c:
        for (payload,) in c.execute("SELECT payload FROM events ORDER BY id"):
            log.add(payload)
    return log


def race_ids() -> list[str]:
    with connect() as c:
        return [r[0] for r in c.execute(
            "SELECT race_id FROM events WHERE type = 'race' ORDER BY id")]
