# Pigeon club race results

Test task: Tech Lead (AI-driven development), Breeze Software.

A service that takes events from loft timers and computes race results, plus a timer
simulator that keeps sending hostile events while the app runs.

## Run (clean machine, Docker only)

```bash
docker compose up --build
```

- API: http://localhost:8000 (interactive docs: http://localhost:8000/docs)
- The simulator starts a race every ~90 s and logs `MATCH` / `MISMATCH` after comparing the app's
  results with the truth it generated: `docker compose logs -f simulator`
- Data lives in the `pgdata` volume, so `docker compose down && docker compose up` keeps everything
  (`down -v` wipes it).

Full check in one command (build, replay the failure scenario, restart, check persistence, read simulator log):

```bash
./scripts/verify.sh
```

Logic tests without Docker or a database:

```bash
pip install -r app/requirements.txt pytest && pytest -q
```

## API

| Method | Path | |
|---|---|---|
| POST | `/events` | One JSON event. `200 {"status":"accepted"}` or `{"status":"duplicate"}` (retries are safe), `409` if a race is re-registered with different data, `422` for invalid events. |
| GET | `/races/{race_id}/results` | `[{"ring": "...", "speed_m_per_min": 1234.56}]`, fastest first. |
| GET | `/races/{race_id}/diagnostics` | For the judges: birds waiting for a clock check, unknown rings per loft, suspicious timers, birds not arrived. |
| GET | `/races` | Race ids. |

## Design in five lines

1. **Store raw events, compute on read.** Duplicates are dropped by a unique key (`timer_id+seq`, `race_id`,
   `old_ring+new_ring`) in PostgreSQL. Results are a pure function of all stored events, so out-of-order delivery,
   a timer that was silent for hours and a ring report that comes a week later all "just work" without reprocessing.
2. **Clocks are handled per timer in `seq` order.** Each `power_on` opens a segment with an unknown offset;
   a `clock_check` in that segment fixes it. No check yet means the bird waits (shown in diagnostics), it is not guessed.
3. **Rings are resolved through `ring_replaced` chains** back to the ring in `entries`. Unreported replacements
   are not guessed either; they surface as unknown rings at a loft.
4. **A bird finishes only in its own loft, after release, first entry only.**
5. **All rules live in one pure module**, `app/results.py`, covered by `tests/`.

Every assumption, with the reasoning: [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md).

## Stack and why

- **Python + FastAPI**: small, readable, typed enough; reviewers can read the whole service in 10 minutes.
- **PostgreSQL 16**: `ON CONFLICT DO NOTHING` gives idempotent ingestion under concurrent retries for free; JSONB keeps
  raw events so new season statistics are just queries.
- **Images**: `python:3.12-slim`, `postgres:16-alpine` — official, free, multi-arch (amd64 + arm64/Apple Silicon).
- **Simulator in stdlib Python**: no dependencies; it carries its own ground truth and checks the app every race.

## Repository map

```
app/results.py        all race rules (pure)
app/db.py             storage, dedupe
app/main.py           HTTP API
simulator/            hostile timer simulator with self-check
tests/scenarios.py    hand-written failure scenario with expected results
tests/test_results.py unit tests of the rules
scripts/replay.py     sends the failure scenario over HTTP, shuffled and duplicated, checks results
scripts/verify.sh     end-to-end check with Docker
AGENTS.md             instructions for AI agents working in this repo
docs/ASSUMPTIONS.md   every decision and why
docs/AI_WORKFLOW.md   how AI agents were used
```

## Not done (time box)

See the end of [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md): season statistics (reliability, lost birds, weather),
sender authentication, UI. The stored raw events make each of those an addition, not a rewrite.
