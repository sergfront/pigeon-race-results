# Agent instructions

These are the rules the AI agents (Claude Code, Codex) followed while building this repo.
Keep following them when changing anything.

## Ground rules
- The source of truth for race results is `app/results.py`: a pure function over stored events.
  No I/O there. Every rule about duplicates, clocks, rings and lofts lives in that file.
- Any change to a results rule starts with a failing test in `tests/test_results.py`,
  then the code. `pytest -q` must stay green.
- Never "fix" a test by changing the expected numbers without writing down why in `docs/ASSUMPTIONS.md`.
- Events are stored raw and results are recomputed on read. Do not add caches or
  denormalised result tables unless there is a measured reason.
- The API contract (`POST /events`, `GET /races/{race_id}/results`) is fixed by the brief.
  Extra endpoints are fine, changing those two is not.
- Every image must stay free and multi-arch (amd64 + arm64). No cloud services, no API keys.

## Workflow that was used
1. Agent reads the brief and writes assumptions to `docs/ASSUMPTIONS.md` first.
2. Agent writes the failure scenarios as tests (`tests/scenarios.py`).
3. Agent implements `app/results.py` until tests pass.
4. Agent wires the API and the database, then the simulator.
5. A separate review pass reads the diff against the brief and the assumptions.
6. Human (me) reviews every change before commit.

## How to check your change
```
pip install -r app/requirements.txt pytest
pytest -q                      # pure logic, no database needed
./scripts/verify.sh            # full stack in Docker: compose up, replay scenario, compare results
```
